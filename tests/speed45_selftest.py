"""Self-test of the 45 rpm mode (version 0.6.2): a recording of an LP cut for 33⅓ but played at 45 rpm is evaluated “as at 33⅓”.

A simulation of 45 rpm from an ideal 33⅓ recording (a physical model): the sound after RIAA at 33⅓ is y33(f) = H(f)·v(f); at an `s`-times higher speed the stylus
velocity is s times higher and the frequency s times higher, so the output is y45(s·f) = s·H(s·f)·v(f) = [s·H(s·f)/H(f)]·y33(f). A recording from 45 rpm is therefore
y33 filtered with the filter s·H(s·f)/H(f) and compressed in time ×1/s (with the same number of samples it is only a different sampling rate of the file fs·s;
with the same sampling rate of the file it is also resampled 20/27).

Standalone:  python tests/speed45_selftest.py        (takes ~3-4 min; writes into a temporary directory)
It is called from run_selftest.py as a separate process.
"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))
os.environ.setdefault("VSA_WORKERS", "1")

S = 1.35


def _sim45(x33, fs33, resample=False):
    """The samples of a “recording from 45 rpm” from an ideal 33⅓ recording (see the introduction). resample=False: the same samples, the sampling rate of the file = fs33·1.35;
    resample=True: the file has fs33 (resampled 20/27)."""
    import numpy as np
    from scipy import fft as sfft, signal
    from vsa import riaa
    n = x33.shape[0]
    nfft = int(sfft.next_fast_len(n + int(0.5 * fs33), real=True))
    Q = 1.0 / riaa.speed_comp(np.fft.rfftfreq(nfft, 1.0 / fs33), S)      # = s·H(s·f)/H(f)
    out = []
    for c in range(x33.shape[1]):
        y = sfft.irfft(sfft.rfft(x33[:, c].astype(np.float64), nfft) * Q, nfft)[:n]
        if resample:
            y = signal.resample_poly(y, 20, 27)
        out.append(y)
    return np.stack(out, 1).astype(np.float32)


def _numkeys(d):
    return {k: v for k, v in (d or {}).items() if isinstance(v, (int, float))}


PHYSICAL_HZ = ("hf_peak_hz", "res_hz", "res_fit_f0")      # the mechanical resonances are given in real Hz (the axis × 1.35)


def _diffs(k33, k45, no=None, abs_tol=0.05, rel_tol=0.01):
    """The keys in which the result at 45 rpm differs from 33⅓. `peak_dbfs` is the peak in the file (at 45 rpm higher by the difference of stylus velocity/RIAA - intended),
    the mechanical frequencies are ×1.35 (intended)."""
    out = []
    for k, va in _numkeys(k33).items():
        if k == "peak_dbfs":
            continue
        vb = k45.get(k)
        if vb is None:
            out.append((no, k, "missing"))
            continue
        if k in PHYSICAL_HZ:
            vb = vb / S
        if abs(va - vb) > abs_tol + rel_tol * abs(va):
            out.append((no, k, round(va, 4), round(vb, 4)))
    return out


def run(check, tmp):
    import numpy as np
    import make_test_wavs as gen
    from pypdf import PdfReader
    from vsa import history, riaa
    from vsa.audioio import AudioSource
    from vsa.core import run_analysis
    from vsa.catalog import get_track
    from vsa.model import Setup
    from vsa.sidejob import run_side_job
    from vsa.wavio import write_wav24, parse_header
    os.makedirs(tmp, exist_ok=True)
    print("\n== Version 0.6.2: a recording from 45 rpm is evaluated as at 33⅓")
    P = lambda n: os.path.join(tmp, n)          # noqa: E731

    # ---------------------------------------------------------- setup
    s33, s45 = Setup(), Setup(rpm=45.0, mains_hz=50.0)
    check("Setup: 33⅓ is the default (stretch 1.0, speed_factor ≈ 1)", s33.stretch == 1.0 and abs(s33.speed_factor - 1.0) < 1e-4 and s33.analysis_view() is s33)
    v = s45.analysis_view()
    check("Setup: 45 rpm -> stretch 1.35; the analysis view has 33⅓, the mains 50/1.35 Hz and view_stretch 1.35",
          abs(s45.stretch - 1.35) < 1e-9 and abs(s45.speed_factor - 1.0) < 1e-5 and abs(v.rpm - 33.333) < 1e-9
          and abs(v.mains_hz - 50.0 / 1.35) < 1e-9 and abs(v.view_stretch - 1.35) < 1e-9 and s45.rpm == 45.0 and s45.view_stretch == 1.0,
          "%s %s %s" % (s45.stretch, v.rpm, v.mains_hz))

    # ---------------------------------------------------------- level and RIAA correction
    c = lambda f: abs(riaa.speed_comp(f, S))        # noqa: E731
    check("Correction: bass and mids −1.5…−2.5 dB (stylus velocity without the RIAA difference), treble ≈ 0 dB",
          abs(c(10.0) - 0.752) < 0.003 and abs(c(1000.0) - 0.832) < 0.003 and abs(c(20000.0) - 0.9976) < 0.003 and abs(c(50.0) - 0.876) < 0.003,
          "%.3f %.3f %.3f" % (c(10.0), c(1000.0), c(20000.0)))
    check("Correction without RIAA (a flat preamp): only the speed 1/1.35", abs(abs(riaa.speed_comp(1234.0, S, "none")) - 1 / 1.35) < 1e-12)
    rng = np.random.default_rng(3)
    xt = (0.2 * rng.standard_normal((50000, 2))).astype(np.float32)
    y = riaa.compensate_speed(_sim45(xt, 48000.0), 48000.0, S)
    err = float(np.sqrt(np.mean((y.astype(np.float64) - xt) ** 2)) / np.sqrt(np.mean(xt.astype(np.float64) ** 2)))
    check("Correction: the 45 rpm simulation and the correction are mutually inverse (error < −100 dB)", err < 1e-5, "%.1f dB" % (20 * np.log10(max(err, 1e-12))))
    check("The correction at stretch = 1 changes nothing", riaa.compensate_speed(xt, 48000.0, 1.0) is xt)

    # ---------------------------------------------------------- AudioSource
    fs33 = 48000
    x33, truth = gen.make_side("ortofon", "A", fs33)
    p33, p45 = P("ort33.wav"), P("ort45.wav")
    write_wav24(p33, x33, fs33)
    x45 = _sim45(x33, fs33)
    write_wav24(p45, x45, int(round(fs33 * S)))
    src = AudioSource(p45, S)
    check("AudioSource: the virtual fs = file fs/1.35, the length is stretched and the samples stay",
          abs(src.fs - fs33) < 1e-6 and src.file_fs == 64800 and abs(src.duration - x33.shape[0] / fs33) < 1e-6 and src.nframes == x33.shape[0], "%s" % src.fs)
    a = src.cut(1000, 5000)
    check("AudioSource.cut: Audio carries stretch and fs_file", a.stretch == S and abs(a.fs_file - 64800) < 1e-6 and a.x.shape[0] == 4000)
    src.close()
    s_plain = AudioSource(p33)
    check("AudioSource without stretching: an integer fs and unchanged behaviour", s_plain.fs == fs33 and isinstance(s_plain.fs, int) and s_plain.stretch == 1.0)
    s_plain.close()

    # ---------------------------------------------------------- one track from a file (run_analysis)
    cfg_old = os.environ.get("VSA_CONFIG_DIR")
    os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_s45_")
    t5 = get_track("ortofon", 5)
    i0, i1 = [int((truth_t) * fs33) for truth_t in (truth[4][1] - 1.5, truth[4][2] + 1.5)]
    seg33, seg45 = P("t5_33.wav"), P("t5_45.wav")
    write_wav24(seg33, x33[i0:i1], fs33)
    write_wav24(seg45, x45[i0:i1], int(round(fs33 * S)))
    r33 = run_analysis(seg33, t5, s33, record_history=False)
    r45 = run_analysis(seg45, t5, s45, record_history=False)
    f33, f45 = r33.key.get("speed_err_pct"), r45.key.get("speed_err_pct")
    check("The track (a 1 kHz tone from 33⅓) plays 1.35 kHz at 45 rpm, but is evaluated as 1 kHz: the same speed deviation",
          f33 is not None and f45 is not None and abs(f33 - f45) < 0.002, "%s / %s %%" % (f33, f45))
    kk = _diffs(r33.key, r45.key, 5, 0.02, 1e-3)
    check("Track: all the numerical results match 33⅓ (level, balance, distortion…)", not kk, str(kk[:5]))
    check("Track: the peak in the file is higher at 45 rpm (the clipping check is done on the original samples)", r45.key["peak_dbfs"] > r33.key["peak_dbfs"] + 0.5,
          "%.1f / %.1f dBFS" % (r33.key["peak_dbfs"], r45.key["peak_dbfs"]))
    check("Track: the report has a note about the conversion from 45 rpm", any("45" in n[1] and "33⅓" in n[1] for n in r45.notes) and not any("natiah" in n[1] for n in r33.notes))
    # without switching to 45 a 1.35 kHz tone would be evaluated as a 35 % speed deviation
    r_wrong = run_analysis(seg45, t5, s33, record_history=False)
    check("Sensitivity check: without the 45 rpm switch the same file is clearly faulty (speed deviation ≫ 10 %)",
          abs(r_wrong.key.get("speed_err_pct", 0)) > 10.0, "%s" % r_wrong.key.get("speed_err_pct"))

    # ---------------------------------------------------------- a whole side: detection, results, PDF, history
    def go(tag, path, st):
        os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_s45_")
        out = P("side_%s.pdf" % tag)
        r = run_side_job([(path, ["A"])], "ortofon", st, out, record_history=True, workers=1)
        return r, out, history.load()
    ra, out_a, h_a = go("33", p33, s33)
    rb, out_b, h_b = go("45", p45, s45)
    nok = lambda r: sum(e.status == "ok" for e in r.entries)       # noqa: E731
    check("Side A: all 15 tracks found and analysed at 33⅓ as well as at 45 rpm", nok(ra) == 15 and nok(rb) == 15, "%d / %d" % (nok(ra), nok(rb)))
    pos_ok = all(abs(ea.match.i0 - eb.match.i0) <= int(0.3 * fs33) and abs(ea.match.i1 - eb.match.i1) <= int(0.3 * fs33)
                 for ea, eb in zip(ra.entries, rb.entries) if ea.match is not None and eb.match is not None)
    check("Detection: the starts and ends of the tracks (samples) match the detection at 33⅓ (within 0.3 s)", pos_ok)
    worst = []
    for ea, eb in zip(ra.entries, rb.entries):
        if ea.result is None or eb.result is None:
            continue
        worst += _diffs(ea.result.key, eb.result.key, ea.track.no)
    print("   key differences (33 vs 45):", worst[:12])
    check("The results of 15 tracks (numerical keys) match: tolerance 0.05 + 1 %", not worst, "%d differences" % len(worst))
    lv = lambda r: [e.status for e in r.entries]        # noqa: E731
    check("The track states are the same", lv(ra) == lv(rb))
    rd = PdfReader(out_b)
    txt = " ".join((rd.pages[i].extract_text() or "") for i in range(min(3, len(rd.pages))))
    check("PDF at 45 rpm: the summary states the rpm and the conversion to 33⅓", "45" in txt and "33" in txt, "")
    check("History: the records have a speed mark (stretch 1.35 vs 1.0) and at 33⅓ they are not used in the comparison with 45",
          all(abs(r.get("stretch", 1.0) - 1.35) < 1e-9 for r in h_b) and all(abs(r.get("stretch", 1.0) - 1.0) < 1e-9 for r in h_a) and len(h_b) == 15)
    # comparison with the history: 45 after 33 has no “previous measurement”
    os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_s45_")
    history.append_records(h_a)
    r_mix = run_analysis(seg45, t5, s45, record_history=False)
    check("History: a measurement at 45 rpm is not compared with measurements at 33⅓", any("The first measurement" in x for x in r_mix.history_cmp), str(r_mix.history_cmp[:1]))
    r_same = run_analysis(seg33, t5, s33, record_history=False)
    check("History: a measurement at 33⅓ is compared with measurements at 33⅓", any("Previous measurement" in x for x in r_same.history_cmp), str(r_same.history_cmp[:1]))

    # ---------------------------------------------------------- a more realistic case: the file has the same fs (resampled), a more limited band
    x45r = _sim45(x33, fs33, resample=True)
    p45r = P("ort45r.wav")
    write_wav24(p45r, x45r, fs33)
    rc, _, _ = go("45r", p45r, s45)
    check("A file from 45 rpm with fs 48 kHz (virtual 35.6 kHz): finds and analyses all 15 tracks", nok(rc) == 15, "%d" % nok(rc))
    # the start time in the stretched axis: i0/virtual_fs; with a resampled file the length in samples is 1/1.35, virtual_fs = 48000/1.35
    t_a = [ea.match.i0 / fs33 for ea in ra.entries if ea.match is not None]
    t_c = [ec.match.i0 / (fs33 / S) for ec in rc.entries if ec.match is not None]
    check("Detection (a file with the same fs): the start times in the stretched axis match 33⅓ (within 0.5 s)",
          len(t_a) == len(t_c) and all(abs(a - b) < 0.5 for a, b in zip(t_a, t_c)), "%s" % [round(a - b, 2) for a, b in zip(t_a, t_c)][:15])
    sp = [(ea.track.no, ea.result.key.get("speed_err_pct"), ec.result.key.get("speed_err_pct")) for ea, ec in zip(ra.entries, rc.entries)
          if ea.result is not None and ec.result is not None and "speed_err_pct" in ea.result.key]
    check("The speed deviation from the tones (a resampled recording) matches 33⅓ (within 0.05 %)", sp and all(abs(a - b) < 0.05 for _, a, b in sp), str(sp[:4]))

    # ---------------------------------------------------------- physical frequencies: the mains hum and the arm resonance (real Hz)
    xs = gen.gen_silent(fs33, dur=30, mains=50.0 / S)          # the hum is in the file at 50 Hz, i.e. in the stretched axis at 50/1.35 Hz
    ps = P("silent45.wav")
    write_wav24(ps, xs, int(round(fs33 * S)))
    t16 = get_track("ap", 16)
    rs45 = run_analysis(ps, t16, s45, record_history=False)
    txt = " ".join(f.text for f in rs45.findings)
    check("A silent groove at 45 rpm: the 50 Hz mains hum is found (in the stretched axis 37 Hz) and reported in real Hz",
          rs45.key.get("hum_n", 0) >= 1 and "50 Hz" in txt and any("mains hum 1× 50" in m.note for m in rs45.metrics), "hum_n=%s" % rs45.key.get("hum_n"))
    xs33 = gen.gen_silent(fs33, dur=30, mains=50.0)
    ps33 = P("silent33.wav")
    write_wav24(ps33, xs33, fs33)
    rs33 = run_analysis(ps33, t16, s33, record_history=False)
    check("A silent groove: the result at 45 rpm (with the hum at a real 50 Hz) corresponds to 33⅓", rs33.key.get("hum_n") == rs45.key.get("hum_n")
          and abs(rs33.key.get("rms_Lateral", 0) - rs45.key.get("rms_Lateral", 1)) < 0.5, "%s / %s dB" % (rs33.key.get("rms_Lateral"), rs45.key.get("rms_Lateral")))
    t15 = get_track("ap", 15)
    kw = dict(first_dwell=8.0, dwell=1.0, mode="anti", gain=0.05, click_rate=0.3)
    xr33 = gen.gen_step_sweep(fs33, 1000, 6, H=gen.lf_res(17.0, 8.0), **kw)
    xr45 = _sim45(gen.gen_step_sweep(fs33, 1000, 6, H=gen.lf_res(17.0 / S, 8.0), **kw), fs33)      # the arm resonance 17 Hz is in the stretched axis at 12.6 Hz (below ~10 Hz of the stretched axis the sweep has no measurable steps)
    pr33, pr45 = P("lfres33.wav"), P("lfres45.wav")
    write_wav24(pr33, xr33, fs33)
    write_wav24(pr45, xr45, int(round(fs33 * S)))
    rr33 = run_analysis(pr33, t15, s33, record_history=False)
    rr45 = run_analysis(pr45, t15, s45, record_history=False)
    h33, h45 = rr33.key.get("res_hz"), rr45.key.get("res_hz")
    check("The arm resonance from the LF sweep at 45 rpm is given in real Hz (≈ 17 Hz as at 33⅓, not 12.6 Hz)",
          h33 is not None and h45 is not None and abs(h33 - h45) < 1.0 and abs(h45 - 17.0) < 1.2, "%s / %s Hz" % (h33, h45))
    shutil.rmtree(tmp, ignore_errors=True)
    os.environ["VSA_CONFIG_DIR"] = cfg_old or tempfile.mkdtemp(prefix="vsa_cfg_")


if __name__ == "__main__":
    FAILS = []

    def check(name, cond, detail=""):
        print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail), flush=True)
        if not cond:
            FAILS.append(name)
    run(check, tempfile.mkdtemp(prefix="vsa_s45_"))
    print("\nDONE:", "ALL OK" if not FAILS else "FAILURES: %s" % FAILS)
    sys.exit(1 if FAILS else 0)
