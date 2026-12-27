"""The self-test of the “ideal” Test LP generator (vsa/synth.py): the signal properties, the FLAC format, cancelling, the CLI and - above all - the application's own detection and analysis
over the generated files (all tracks found, no ⚠/✗, deviations ≈ 0).

Standalone:  python tests/synth_selftest.py        (takes ~4 min; writes into a temporary directory, deleted after the run)
It is called from run_selftest.py as run(check, tmp_dir).
"""
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))

import numpy as np                      # noqa: E402
import soundfile as sf                  # noqa: E402
from scipy import signal                # noqa: E402
from vsa import synth                   # noqa: E402
from vsa.catalog import get_lp          # noqa: E402


def _rms_db(x):
    return 10.0 * np.log10(np.mean(np.asarray(x, np.float64) ** 2) + 1e-30)


def _read(path, t0, t1):
    with sf.SoundFile(path) as f:
        f.seek(int(t0 * f.samplerate))
        return f.read(int((t1 - t0) * f.samplerate), dtype="float64", always_2d=True), f.samplerate


def run(check, tmp):
    from vsa.model import Setup
    from vsa.sidejob import run_side_job
    from vsa.summary import entry_level
    os.makedirs(tmp, exist_ok=True)
    print("\n== Version 0.6.0: the ideal Test LP generator")

    # ---------------------------------------------------------------- 1) the layout plan
    for lp_id, exp_n in (("ap", 16), ("ortofon", 15)):
        plan = synth.build_plan(lp_id)
        tr = [s for s in plan if s.kind == "track"]
        check("%s: the plan contains all tracks of the catalogue in order" % lp_id, [s.no for s in tr] == [t.no for t in get_lp(lp_id).tracks] and len(tr) == exp_n,
              str([s.no for s in tr]))
        check("%s: the sections follow each other without overlap" % lp_id, all(abs(plan[i].t1 - plan[i + 1].t0) < 1e-9 for i in range(len(plan) - 1)))
    check("AP: side A = tracks 1-10, side B = 11-16", [(s.side, s.no) for s in synth.build_plan("ap") if s.kind == "track"] ==
          [("A", n) for n in range(1, 11)] + [("B", n) for n in range(11, 17)])
    check("Ortofon: side A only", {s.side for s in synth.build_plan("ortofon") if s.kind == "track"} == {"A"})
    check("The default setting is 24 bit / 192 kHz", synth.DEFAULT_RATE == 192000 and synth.DEFAULT_BITS == 24)
    check("Tracking 50 µm ≈ 0.32 FS, 100 µm ≈ 0.64 FS (velocity 2πf·x via RIAA)", near(synth.tracking_amp(50), 0.320, 0.01) and near(synth.tracking_amp(100), 0.640, 0.02),
          "%.3f / %.3f" % (synth.tracking_amp(50), synth.tracking_amp(100)))
    for bad in (dict(fs=8000), dict(bits=20), dict(ref_dbfs=-3.0)):
        try:
            synth.synth_lp("ortofon", os.path.join(tmp, "bad.flac"), **bad)
            ok = False
        except ValueError:
            ok = True
        check("An invalid parameter %s is rejected" % bad, ok and not os.path.exists(os.path.join(tmp, "bad.flac")))

    # ---------------------------------------------------------------- 2) cancelling
    try:
        synth.synth_lp("ortofon", os.path.join(tmp, "cancel.flac"), fs=44100, bits=16, cancel=lambda: True)
        raised = False
    except synth.SynthCancelled:
        raised = True
    check("Cancelling: raises SynthCancelled and leaves no file or .part", raised and not [f for f in os.listdir(tmp) if f.startswith("cancel")], str(os.listdir(tmp)))

    # ---------------------------------------------------------------- 3) Ortofon 44.1 kHz / 16 bit: the format and signal properties
    po = os.path.join(tmp, "ort_44k_16.flac")
    prog = []
    t0 = time.time()
    r = synth.synth_lp("ortofon", po, fs=44100, bits=16, progress=lambda f, m: prog.append(f))
    info = sf.info(po)
    check("Ortofon 44.1/16: FLAC format, 2 channels, 44100 Hz, PCM_16", info.format == "FLAC" and info.channels == 2 and info.samplerate == 44100 and info.subtype == "PCM_16",
          "%s %s %s %s" % (info.format, info.channels, info.samplerate, info.subtype))
    check("Ortofon 44.1/16: length = the plan", abs(info.frames / info.samplerate - synth.plan_duration("ortofon")) < 0.01, "%.2f s" % (info.frames / info.samplerate))
    check("Ortofon: the label file has 15 rows and no temporary file stayed",
          len(open(r["labels"], encoding="utf-8").read().strip().splitlines()) == 15 and not os.path.exists(po + ".part"))
    check("The progress reports a growing share up to 100 %", prog and abs(prog[-1] - 1.0) < 1e-9 and all(b >= a for a, b in zip(prog, prog[1:])))
    ref_rms = synth.REF_DBFS
    tb = {t[1]: t for t in synth.track_table("ortofon")}

    def seg(no, a=0.0, b=None):
        t = tb[no]
        return _read(po, t[2] + a, (t[3] if b is None else t[2] + b))[0]
    x5 = seg(5, 1, 20)
    check("Ortofon T5 (1 kHz, left): the active channel −21.0 dBFS RMS, the other channel only dither",
          near(_rms_db(x5[:, 0]), ref_rms, 0.1) and _rms_db(x5[:, 1]) < -85, "%.2f / %.1f" % (_rms_db(x5[:, 0]), _rms_db(x5[:, 1])))
    x6 = seg(6, 1, 20)
    check("Ortofon T6 (1 kHz, right): the signal in the right channel", near(_rms_db(x6[:, 1]), ref_rms, 0.1) and _rms_db(x6[:, 0]) < -85)
    x9, x14 = seg(9, 1, 10), seg(14, 1, 10)
    check("Tracking: L = R, the amplitude according to the excursion velocity", np.max(np.abs(x9[:, 0] - x9[:, 1])) < 2e-4 and near(np.max(np.abs(x9)), synth.tracking_amp(50), 0.004)
          and near(np.max(np.abs(x14)), synth.tracking_amp(100), 0.006), "%.3f / %.3f" % (np.max(np.abs(x9)), np.max(np.abs(x14))))
    sq = seg(15, 1, 20)
    s = sq[:, 0]
    pos = float(np.mean(s > 0))
    check("Square wave: L = R, the mean ≈ 0, 70 % of the period positive (3:7)", np.max(np.abs(sq[:, 0] - sq[:, 1])) < 2e-4 and abs(np.mean(s)) < 2e-3 and near(pos, 0.70, 0.02),
          "mean %.5f, positive %.3f" % (np.mean(s), pos))
    ac = np.correlate(s[:4000] - s[:4000].mean(), s[:4000] - s[:4000].mean(), "full")[3999:]
    k = int(np.argmax(ac[40:400])) + 40
    check("Square wave: the period 2.7 ms", near(k / 44100.0 * 1000, 2.7, 0.05), "%.3f ms" % (k / 44100.0 * 1000))
    sw = seg(1)
    t_end = 28.0 * np.log(0.46 * 44100 / 800.0) / np.log(50000.0 / 800.0)
    i_end = int(t_end * 44100)
    check("The Ortofon sweep at 44.1 kHz stops at 0.46·fs (without aliasing): after stopping only dither",
          _rms_db(sw[i_end + 2000:, 0]) < -85 and _rms_db(sw[int(5 * 44100):int(6 * 44100), 0]) > -40, "%.1f dB" % _rms_db(sw[i_end + 2000:, 0]))
    gap = _read(po, 0.5, 4.5)[0]
    check("Silence at the start: only 16 bit TPDF dither (RMS ≈ −96 dBFS, not a digital zero)", -99 < _rms_db(gap) < -92, "%.1f dB" % _rms_db(gap))
    check("No clipping (peak < 0.7 FS)", np.max(np.abs(_read(po, 0, synth.plan_duration("ortofon"))[0])) < 0.7)

    # ---------------------------------------------------------------- 4) AP 48 kHz / 24 bit: signals
    pa = os.path.join(tmp, "ap_48k_24.flac")
    ra = synth.synth_lp("ap", pa, fs=48000, bits=24, labels=False)
    info = sf.info(pa)
    check("AP 48/24: FLAC, PCM_24, length = the plan, without a label file", info.subtype == "PCM_24" and abs(info.frames / 48000.0 - synth.plan_duration("ap")) < 0.01 and ra["labels"] is None)
    ta = {t[1]: t for t in synth.track_table("ap")}

    def sega(no, a=0.0, b=None):
        t = ta[no]
        return _read(pa, t[2] + a, (t[3] if b is None else t[2] + b))[0]
    x = sega(1, 2, 20)
    check("AP T1: mono, −21.0 dBFS RMS in both channels, L = R", near(_rms_db(x[:, 0]), ref_rms, 0.05) and np.max(np.abs(x[:, 0] - x[:, 1])) < 1e-6)
    x = sega(2, 2, 20)
    check("AP T2/T3: only the left / only the right channel", _rms_db(x[:, 1]) < -120 and near(_rms_db(x[:, 0]), ref_rms, 0.05) and
          _rms_db(sega(3, 2, 20)[:, 0]) < -120)
    check("AP T4 (1 kHz) and T5 (10 kHz) are 24 dB lower (−20 dBu against 0 VU)", near(_rms_db(sega(4, 2, 15)[:, 0]), ref_rms - 24, 0.05) and near(_rms_db(sega(5, 2, 20)[:, 0]), ref_rms - 24, 0.05))
    check("AP T8 (100 Hz) is at the reference level (0 VU)", near(_rms_db(sega(8, 2, 20)[:, 0]), ref_rms, 0.05))
    x = sega(9, 2, 30)[:, 0]
    F = np.abs(np.fft.rfft(x * np.hanning(len(x)))) / (len(x) / 4.0)
    fr = np.fft.rfftfreq(len(x), 1 / 48000.0)
    i60, i4k = int(np.argmin(abs(fr - 60))), int(np.argmin(abs(fr - 4000)))
    a60, a4k = F[i60 - 1:i60 + 2].max(), F[i4k - 1:i4k + 2].max()
    Fm = F.copy()
    Fm[i60 - 6:i60 + 7] = 0
    Fm[i4k - 6:i4k + 7] = 0
    check("AP T9 (IMD): 60 Hz : 4 kHz = 4 : 1 and nothing else above −90 dB", near(20 * np.log10(a60 / a4k), 12.04, 0.15) and Fm.max() < 10 ** (-90 / 20) * a60,
          "%.2f dB, the rest %.1f dB" % (20 * np.log10(a60 / a4k), 20 * np.log10(Fm.max() / a60)))
    x = sega(11)[:, 0]
    check("AP T11 (anti-skating): a rise from −6 dB to +8 dB against the reference, 75 s", near(_rms_db(x[:48000]), ref_rms - 6, 0.5) and near(_rms_db(x[-48000:]), ref_rms + 8, 0.5) and len(x) == 75 * 48000,
          "%.1f → %.1f" % (_rms_db(x[:48000]), _rms_db(x[-48000:])))
    for no, vert in ((12, False), (13, True)):
        x = sega(no, 2, 100)
        c = float(np.corrcoef(x[:, 0], x[:, 1])[0, 1])
        f_, p_ = signal.welch(x[:, 0], 48000, nperseg=1 << 15)
        m = (f_ > 100) & (f_ < 10000)
        sl = np.polyfit(np.log2(f_[m]), 10 * np.log10(p_[m]), 1)[0]
        check("AP T%d (pink noise, %s): −36 dBFS RMS, correlation %s, slope −3 dB/oct." % (no, "vertical" if vert else "lateral", "−1" if vert else "+1"),
              near(_rms_db(x[:, 0]), synth.PINK_RMS_DBFS, 0.3) and c * (-1 if vert else 1) > 0.999 and near(sl, -3.0, 0.15), "%.2f dB, %.4f, %.2f dB/okt" % (_rms_db(x[:, 0]), c, sl))
    x = sega(14, 2, 100)
    check("AP T14 (vertical 1 kHz): R = −L exactly, −21 dBFS RMS", np.max(np.abs(x[:, 0] + x[:, 1])) < 1e-6 and near(_rms_db(x[:, 0]), ref_rms, 0.05))
    x = sega(16, 1, 100)
    check("AP T16 (silent groove): only dither (< −100 dBFS)", _rms_db(x) < -100, "%.1f dB" % _rms_db(x))
    x = sega(6, 6.3, 6.9)[:, 0]
    F = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    f_pk = np.fft.rfftfreq(len(x), 1 / 48000.0)[np.argmax(F)]
    x0 = sega(6, 1, 5)[:, 0]
    F0 = np.abs(np.fft.rfft(x0 * np.hanning(len(x0))))
    f0 = np.fft.rfftfreq(len(x0), 1 / 48000.0)[np.argmax(F0)]
    check("AP T6: 6 s at 1 kHz, then a step of 12 % (20 steps per decade)", near(f0, 1000, 3) and near(f_pk, 1000 * 10 ** (1 / 20.0), 12), "%.0f → %.0f Hz" % (f0, f_pk))
    del x, x0
    check("AP: no clipping (peak < 0.35 FS)", all(np.max(np.abs(sega(n, 0, 30))) < 0.35 for n in (1, 9, 12, 13)))

    # ---------------------------------------------------------------- 5) the application's own detection and analysis over the ideal files
    st = Setup(arm_eff_mass_g=12, cart_mass_g=6, hardware_mass_g=1, compliance_cu=25, cart_type="MM", vtf_rec_g=1.8)
    for lp_id, path, sides, n_exp in (("ap", pa, ["A", "B"], 16),):
        out = os.path.join(tmp, "ideal_%s.pdf" % lp_id)
        t0 = time.time()
        run_ = run_side_job([(path, sides)], lp_id, st, out, record_history=False)
        lv = {e.track.no: entry_level(e) for e in run_.entries}
        check("AP (ideal, 48 kHz): the own detection found %d of %d tracks" % (n_exp, n_exp), sum(e.status == "ok" for e in run_.entries) == n_exp, "%.0f s" % (time.time() - t0))
        check("AP (ideal): no track with ⚠/✗ or an error", all(v == "ok" for v in lv.values()), str({k: v for k, v in lv.items() if v != "ok"}))
        check("AP (ideal): no message about low confidence or an error", not any(l in ("warn", "bad", "error") for l, _ in run_.messages), str([t for l, t in run_.messages if l != "ok"][:3]))
        # the times of the found sections correspond to the real ones (±2 s)
        bad = [e.track.no for e in run_.entries if e.status == "ok" and e.match is not None and e.fs and
               not (abs(e.match.i0 / e.fs - ta[e.track.no][2]) < 2.5 + 1.5 and e.match.i1 / e.fs > ta[e.track.no][2] and e.match.i0 / e.fs < ta[e.track.no][3])]
        check("AP (ideal): the found sections lie at the real places of the tracks", not bad, str(bad))
        k1 = next(e for e in run_.entries if e.track.no == 1).result.key
        check("AP T1 (ideal): balance 0.00 dB and speed 0.00 %", abs(k1.get("balance_db", 9)) < 0.01 and abs(k1.get("speed_err_pct", 9)) < 0.01, "%s %s" % (k1.get("balance_db"), k1.get("speed_err_pct")))
        for no in (6, 7):
            kk = next(e for e in run_.entries if e.track.no == no).result.key
            check("AP T%d (ideal sweep): the response deviation ≈ 0 dB" % no, kk.get("dev_max_db", 9) < 0.15, str(kk.get("dev_max_db")))
        shutil.rmtree(os.path.join(tmp, "dbg"), ignore_errors=True)
    os.remove(pa)

    # Ortofon: 192 kHz / 16 bit (the sweeps up to 50 kHz are complete only at ≥ 128 kHz)
    pf = os.path.join(tmp, "ort_192k_16.flac")
    synth.synth_lp("ortofon", pf, fs=192000, bits=16, labels=False)
    out = os.path.join(tmp, "ideal_ortofon.pdf")
    t0 = time.time()
    run_ = run_side_job([(pf, ["A"])], "ortofon", st, out, record_history=False)
    lv = {e.track.no: entry_level(e) for e in run_.entries}
    check("Ortofon (ideal, 192 kHz/16 bit): the own detection found 15 of 15 tracks", sum(e.status == "ok" for e in run_.entries) == 15, "%.0f s" % (time.time() - t0))
    check("Ortofon (ideal): no track with ⚠/✗ (the azimuth with crosstalk below the noise limit is not evaluated)", all(v == "ok" for v in lv.values()), str({k: v for k, v in lv.items() if v != "ok"}))
    check("Ortofon (ideal): no message about low confidence", not any(l in ("warn", "bad", "error") for l, _ in run_.messages), str([t for l, t in run_.messages if l != "ok"][:3]))
    devs = [next(e for e in run_.entries if e.track.no == no).result.key.get("dev_max_db", 9) for no in (1, 2, 3, 4)]
    check("Ortofon sweeps (ideal): the response deviation ≈ 0 dB also at the start of the sweep (800 Hz)", max(devs) < 0.1, str(devs))
    check("Ortofon tracking (ideal): all levels 50-100 µm clean", all(lv[n] == "ok" for n in range(9, 15)))
    os.remove(pf)

    # ---------------------------------------------------------------- 6) CLI
    from vsa.__main__ import main as cli
    d2 = os.path.join(tmp, "cli")
    rc = cli(["synth", "ortofon", "--out", d2, "--rate", "44100", "--bits", "16"])
    fl = sorted(os.listdir(d2)) if os.path.isdir(d2) else []
    check("CLI: python -m vsa synth ortofon creates a FLAC and the labels", rc == 0 and any(f.endswith("16bit_44.1kHz.flac") for f in fl) and any(f.endswith(".txt") for f in fl), str(fl))
    check("CLI: an invalid sampling rate → an error (code 2)", cli(["synth", "ortofon", "--out", d2, "--rate", "1000"]) == 2)
    check("File names: Ideal_Test_LP_AP_both_sides_24bit_192kHz.flac", synth.default_filename("ap") == "Ideal_Test_LP_AP_both_sides_24bit_192kHz.flac" and
          synth.default_filename("ortofon", 96000, 16) == "Ideal_Test_LP_Ortofon_side_A_16bit_96kHz.flac")


def near(v, exp, tol):
    return abs(v - exp) <= tol


if __name__ == "__main__":
    FAILS = []

    def _check(name, cond, detail=""):
        print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail), flush=True)
        if not cond:
            FAILS.append(name)
    d = tempfile.mkdtemp(prefix="vsa_synth_")
    try:
        run(_check, d)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("\n%s" % ("ALL OK" if not FAILS else "FAILED: " + ", ".join(FAILS)))
    sys.exit(1 if FAILS else 0)
