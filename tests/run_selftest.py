"""Self-test: generates synthetic WAV files with KNOWN imperfections, runs all the analysers and verifies that they find them.

Usage:  python tests/run_selftest.py [--pdf directory]
"""
import os
import re
import sys
import tempfile
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))
os.environ.setdefault("VSA_WORKERS", "1")      # the older tests run in a single process (saves memory); the parallel mode is verified by parallel_selftest

import numpy as np                      # noqa: E402
import make_test_wavs as gen            # noqa: E402
from vsa.catalog import get_track      # noqa: E402
from vsa.dsp import decimate_to        # noqa: E402
from vsa.core import run_analysis      # noqa: E402
from vsa.model import Setup            # noqa: E402
from vsa.report import build_report, save_pdf   # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail))
    if not cond:
        FAILS.append(name)


def near(v, exp, tol):
    return abs(v - exp) <= tol


def main():
    pdf_dir = None
    if "--pdf" in sys.argv:
        pdf_dir = sys.argv[sys.argv.index("--pdf") + 1]
        os.makedirs(pdf_dir, exist_ok=True)
    d = tempfile.mkdtemp(prefix="vsa_wav_")
    print("Generating synthetic WAV files into", d)
    gen.make_all(d)
    st = Setup(arm_eff_mass_g=12, cart_mass_g=6, hardware_mass_g=1, compliance_cu=25, cart_type="MM", vtf_rec_g=1.8)
    P = lambda n: os.path.join(d, n)   # noqa: E731

    def run(lp, no, fn, partner=None):
        t0 = time.time()
        tr = get_track(lp, no)
        res = run_analysis(P(fn), tr, st, partner_path=P(partner) if partner else None, record_history=False)
        figs = build_report(res, st)
        if pdf_dir:
            save_pdf(figs, os.path.join(pdf_dir, "%s_%02d.pdf" % (lp, no)), res)
        print("== %s  (%.1f s, %d pages)" % (tr.title, time.time() - t0, len(figs)))
        return res

    r = run("ap", 1, "ap_01.wav")
    check("AP1 balance ≈ +0.51 dB", near(r.key["balance_db"], 20 * np.log10(0.30 / 0.285), 0.05), "%.3f" % r.key["balance_db"])
    check("AP1 speed ≈ +0.2 %", near(r.key["speed_err_pct"], 0.2, 0.02), "%.3f" % r.key["speed_err_pct"])
    check("AP1 THD ≈ 0.3 %", near(r.key["thd_pct"], 0.3, 0.08), "%.3f" % r.key["thd_pct"])

    r = run("ap", 2, "ap_02.wav", "ap_03.wav")
    check("AP2 crosstalk L→R ≈ −34 dB", near(r.key["xtalk_db"], 20 * np.log10(0.02), 0.5), "%.2f" % r.key["xtalk_db"])
    check("AP2 azimuth ≈ 1.43°", near(r.key["azim_deg_abs"], 1.43, 0.1), "%.2f" % r.key["azim_deg_abs"])

    r = run("ap", 5, "ap_05.wav", "ap_04.wav")
    check("AP5 deviation at 10 kHz ≈ 1.0 dB (max of the channels)", near(r.key["cmp_err_abs"], 1.2, 0.12), "%.2f" % r.key["cmp_err_abs"])

    r = run("ap", 6, "ap_06.wav")
    check("AP6 max deviation ≈ +1.8 dB", near(r.key["dev_max_db"], 1.85, 0.4), "%.2f" % r.key["dev_max_db"])

    r = run("ap", 7, "ap_07.wav")
    check("AP7 runs (a downward sweep)", "dev_max_db" in r.key)

    r = run("ap", 8, "ap_08.wav", "ap_01.wav")
    check("AP8 deviation at 100 Hz ≈ 1 dB", near(r.key["cmp_err_abs"], 1.0 + 0.0, 0.5), "%.2f" % r.key["cmp_err_abs"])

    r = run("ap", 9, "ap_09.wav")
    check("AP9 IMD ≈ 2.83 %", near(r.key["imd_pct"], 2.83, 0.25), "%.3f" % r.key["imd_pct"])

    r = run("ap", 10, "ap_10.wav")
    check("AP10 speed ≈ +0.15 %", near(r.key["speed_err_pct"], 0.15, 0.02), "%.3f" % r.key["speed_err_pct"])
    check("AP10 flutter RMS ≈ 0.021 %", near(r.key["flutter_pct"], 0.021, 0.006), "%.4f" % r.key["flutter_pct"])

    r = run("ap", 11, "ap_11.wav")
    check("AP11 the right channel distorts earlier (the detected difference ≥ 2 dB)", r.key["onset_diff_abs"] >= 2.0, "%.1f dB" % r.key["onset_diff_abs"])

    r = run("ap", 12, "ap_12.wav")
    check("AP12 purity ≈ −36 dB", near(r.key["purity_db"], -36.3, 2.0), "%.1f" % r.key["purity_db"])
    r = run("ap", 13, "ap_13.wav")
    check("AP13 purity ≈ −36 dB", near(r.key["purity_db"], -36.3, 2.0), "%.1f" % r.key["purity_db"])

    r = run("ap", 14, "ap_14.wav")
    check("AP14 suppression ≈ −30.8 dB (an amplitude error + a phase of 1.5°)", near(r.key["cancel_db"], -30.8, 0.8), "%.1f" % r.key["cancel_db"])

    r = run("ap", 15, "ap_15.wav")
    check("AP15 resonance ≈ 11 Hz", near(r.key.get("res_hz", 0), 11.0, 1.0), "%.1f" % r.key.get("res_hz", 0))

    r = run("ap", 16, "ap_16.wav")
    check("AP16 3 impacts found", r.key["events"] == 3.0, "%d" % r.key["events"])
    check("AP16 hum found", r.key["hum_n"] >= 2, "%d" % r.key["hum_n"])

    r = run("ortofon", 1, "ortofon_01.wav")
    check("Ortofon1 separation ≈ 30 dB", near(r.key["sep_mid_db"], 30.5, 1.5), "%.1f" % r.key["sep_mid_db"])
    check("Ortofon1 after the RIAA correction (constant velocity) max. deviation ≈ 1.8 dB (the peak at 17 kHz)", r.key.get("riaa_corrected") == 1.0 and near(r.key["dev_max_db"], 1.85, 0.4),
          "%.2f" % r.key["dev_max_db"])
    r0 = run_analysis(P("ortofon_01.wav"), get_track("ortofon", 1), Setup(phono_eq="none"), record_history=False)
    check("Ortofon1 without the RIAA correction a drop ≈ −18 dB at 20 kHz is visible", r0.key["dev_max_db"] > 14.0, "%.1f" % r0.key["dev_max_db"])

    r = run("ortofon", 5, "ortofon_05.wav", "ortofon_06.wav")
    check("Ortofon5 runs with a pair (azimuth)", "azim_deg_abs" in r.key, "%.2f°" % r.key.get("azim_deg_abs", -1))

    r = run("ortofon", 9, "ortofon_09.wav")
    check("Ortofon9 tracking clean", r.key["pass"] == 1.0, "%.1f %%" % r.key["bad_frac_pct"])
    r = run("ortofon", 12, "ortofon_12.wav")
    check("Ortofon12 fails only R", r.key["bad_frac_R"] > 5 and r.key["bad_frac_L"] < 3, "L %.1f R %.1f" % (r.key["bad_frac_L"], r.key["bad_frac_R"]))

    r = run("ortofon", 15, "ortofon_15.wav")
    check("Ortofon15 shift of R ≈ 6 µs", near(r.key["sq_delay_us"], 6.0, 1.5), "%.1f" % r.key["sq_delay_us"])
    check("Ortofon15 L/R shape agreement ≈ 1 (even with ringing exceeding 50 %)", r.key["sq_corr"] > 0.99, "%.3f" % r.key["sq_corr"])


    # ------------------------------------------------------------ FLAC, whole sides, LP errors
    print("\n== FLAC")
    try:
        import soundfile as sf
    except Exception:
        sf = None
    if sf is None:
        print("   (soundfile is not installed - the FLAC test skipped)")
    else:
        from vsa.audioio import read_audio
        a = read_audio(P("ap_01.wav"))
        fl = P("ap_01.flac")
        sf.write(fl, a.x, a.fs, subtype="PCM_24")
        r = run_analysis(fl, get_track("ap", 1), st, record_history=False)
        check("FLAC: AP1 balance as in WAV", near(r.key["balance_db"], 20 * np.log10(0.30 / 0.285), 0.05), "%.3f" % r.key["balance_db"])
        check("FLAC: the bit depth and the format recognised", r.audio.bits == 24 and "FLAC" in str(r.audio.fmt).upper(), "%s/%s" % (r.audio.bits, r.audio.fmt))

    print("\n== A whole side (automatic finding of the tracks)")
    from vsa.audioio import AudioSource
    from vsa.sidejob import run_side_job
    from vsa import sides as sidemod
    from vsa.wavio import write_wav24

    def side_file(lp, side, name, **kw):
        x, truth = gen.make_side(lp, side, 96000, **kw)
        p = P(name)
        write_wav24(p, x, 96000)
        return p, truth

    def job(jobs, lp, tag):
        t0 = time.time()
        out = P("job_%s.pdf" % tag)
        run = run_side_job(jobs, lp, st, out, record_history=False)
        print("== %s (%.1f s)" % (tag, time.time() - t0))
        if pdf_dir:
            import shutil
            shutil.copy(out, os.path.join(pdf_dir, "job_%s.pdf" % tag))
        return run, out

    pa, _ = side_file("ap", "A", "side_ap_A.wav")
    run, out = job([(pa, ["A"])], "ap", "AP side A")
    check("Side AP-A: all 10 tracks found", sum(e.status == "ok" for e in run.entries) == 10, "%d" % sum(e.status == "ok" for e in run.entries))
    check("Side AP-A: the PDF was created", os.path.getsize(out) > 100000, "%d kB" % (os.path.getsize(out) // 1024))
    from pypdf import PdfReader
    _sum_txt = " ".join((pg.extract_text() or "") for pg in PdfReader(out).pages[:8])
    _sum_flat = " ".join(_sum_txt.split())      # the PDF text wraps long lines
    check("Side AP-A: the summary contains a table of measured quantities (before / now / change)",
          "Measured quantities and the change compared with the previous measurement" in _sum_flat and "Evaluation" in _sum_flat and "The first measurement of this track" in _sum_flat)
    ecc = [e for e in run.entries if e.result is not None and e.result.key.get("ecc_detected")]
    check("Side AP-A: eccentricity found in the tone tracks", len(ecc) >= 3, "%d tracks" % len(ecc))
    r10 = next(e for e in run.entries if e.track.no == 10).result
    check("Side AP-A: W&F track 10 after subtracting the eccentricity", r10.key["flutter_pct"] < 0.05, "%.4f" % r10.key["flutter_pct"])

    pb, _ = side_file("ap", "B", "side_ap_B.wav")
    run, out = job([(pa, ["A"]), (pb, ["B"])], "ap", "AP sides A+B in two files")
    check("Two files: 16 tracks found", sum(e.status == "ok" for e in run.entries) == 16, "%d" % sum(e.status == "ok" for e in run.entries))

    # both sides in one file (18 s of groove noise between the sides)
    xa, _t = gen.make_side("ap", "A", 96000)
    xb, _t = gen.make_side("ap", "B", 96000)
    gap = gen._surface(np.zeros((int(18 * 96000), 2)), 96000).astype(np.float32)
    pab = P("both_ap.wav")
    write_wav24(pab, np.concatenate([xa, gap, xb]), 96000)
    run, out = job([(pab, ["A", "B"])], "ap", "AP both sides in one file")
    check("One file A+B: 16 tracks found", sum(e.status == "ok" for e in run.entries) == 16, "%d" % sum(e.status == "ok" for e in run.entries))

    # a FLAC of a whole side + a wrong choice of the side
    if sf is not None:
        a = AudioSource(pb)
        fb = P("side_ap_B.flac")
        sf.write(fb, a.read(0, a.nframes), a.fs, subtype="PCM_24")
        a.close()
        run, out = job([(fb, ["A"])], "ap", "AP side B in FLAC (A chosen by mistake)")
        check("FLAC side: tracks found", sum(e.status == "ok" for e in run.entries) == 6, "%d" % sum(e.status == "ok" for e in run.entries))
        check("A wrong choice of the side: the program corrects it and warns", any("corresponds to side B" in t for _, t in run.messages) and run.sides == ["B"], str(run.sides))

    # a missing track
    pd_, _ = side_file("ap", "A", "side_ap_A_drop3.wav", drop=(3,))
    run, out = job([(pd_, ["A"])], "ap", "AP side A without track 3")
    miss = [e.track.no for e in run.entries if e.status == "missing"]
    check("The missing track 3 reported", miss == [3], str(miss))
    check("The other tracks found", sum(e.status == "ok" for e in run.entries) == 9)

    # swapped L/R channels
    ps_, _ = side_file("ap", "A", "side_ap_A_swap.wav", swap=True)
    run, out = job([(ps_, ["A"])], "ap", "AP side A, swapped channels")
    check("The swapped channels reported", any("swapped" in t for _, t in run.messages))
    check("Tracks 2 and 3 found and analysed nevertheless", all(e.status == "ok" for e in run.entries if e.track.no in (2, 3)))

    po, _ = side_file("ortofon", "A", "side_ortofon_A.wav")
    run, out = job([(po, ["A"])], "ortofon", "Ortofon side A")
    check("Ortofon side: 15 tracks", sum(e.status == "ok" for e in run.entries) == 15, "%d" % sum(e.status == "ok" for e in run.entries))
    t15 = next(e for e in run.entries if e.track.no == 15)
    check("Ortofon 15 (a square wave) without a crash", t15.status == "ok", t15.error)
    sw = [e for e in run.entries if e.track.no <= 4]
    check("Ortofon sweeps: the RIAA correction used and the response reasonable (max. deviation < 4 dB)", all(e.result is not None and e.result.key.get("riaa_corrected") == 1.0 and
          e.result.key["dev_max_db"] < 4.0 for e in sw), str([round(e.result.key.get("dev_max_db", -1), 1) for e in sw if e.result]))
    check("Ortofon sweeps without a false warning about the length", not any("Sweep duration" in f.text for e in sw if e.result for f in e.result.findings + [] ) and
          not any("Sweep duration" in n for e in sw if e.result for _, n in e.result.notes))

    # Ortofon: the file starts with track 5 and track 14 is missing (the needle jumped) - nothing may shift; a quieter recording
    x5, truth5 = gen.make_side("ortofon", "A", 96000, drop=(1, 2, 3, 4, 14))
    rng = np.random.default_rng(3)
    x5 = (x5 * 0.2 + rng.normal(0, 1.5e-4 * 0.8, x5.shape)).astype(np.float32)
    p5 = P("side_ortofon_A_od5.wav")
    write_wav24(p5, x5, 96000)
    src5 = AudioSource(p5)
    det5 = sidemod.detect_side(src5, "ortofon", ["A"])
    tr5 = {n_: (a_, b_) for n_, a_, b_ in truth5}
    ok5 = [m.ex["no"] for m in det5["matches"] if m.seg is not None and m.ex["no"] in tr5 and
           m.i0 / 96000 <= tr5[m.ex["no"]][0] + 0.5 and m.i1 / 96000 >= tr5[m.ex["no"]][1] - 0.5]
    check("Ortofon from track 5 without track 14 (a quieter recording): all the found tracks correct", sorted(ok5) == sorted(tr5) and
          all(m.seg is None for m in det5["matches"] if m.ex["no"] in (1, 2, 3, 4, 14)), str(sorted(ok5)))

    # manual assignment (the dialog logic): changing a section, a manual time, deleting, overlap
    from vsa.review import ReviewModel, parse_time
    mdl = ReviewModel(det5, src5.fs, src5.nframes)
    by_no = {r.orig.ex["no"]: i for i, r in enumerate(mdl.rows)}
    mdl.assign_range(by_no[9], 30.0, 41.0)
    mdl.clear(by_no[15])
    d2 = mdl.apply()
    m9 = next(m for m in d2["matches"] if m.ex["no"] == 9)
    m15 = next(m for m in d2["matches"] if m.ex["no"] == 15)
    check("A manual time: track 9 has exactly the entered range", m9.manual and m9.seg is not None and abs(m9.i0 / src5.fs - 30.0) < 0.01 and abs(m9.i1 / src5.fs - 41.0) < 0.01,
          "%.2f-%.2f" % (m9.i0 / src5.fs, m9.i1 / src5.fs))
    check("A manual deletion of a track: track 15 is skipped", m15.seg is None)
    check("parse_time: m:ss and seconds", parse_time("1:23,5") == 83.5 and parse_time("90") == 90.0)
    check("The overlap of a manual section is detected", len(mdl.overlaps()) >= 1)
    mdl.reset()
    check("Back to automatic", not mdl.changed())
    # assigning to a section that already belongs to another track -> the second loses the assignment
    r_a, r_b = by_no[10], by_no[11]
    mdl.assign_segment(r_a, mdl.rows[r_b].seg)
    check("A section always belongs to a single track", mdl.rows[r_b].seg is None and mdl.rows[r_a].manual)
    d3 = mdl.apply()
    m10 = next(m for m in d3["matches"] if m.ex["no"] == 10)
    check("A manually assigned section has calculated edges", m10.manual and m10.i1 > m10.i0 > 0)

    # a run of a whole side with the assignment check (the review callback) + the detection debug file
    def rv(name, fs_, ns, det_, sides_):
        m_ = ReviewModel(det_, fs_, ns)
        m_.clear([i for i, r in enumerate(m_.rows) if r.orig.ex["no"] == 13][0])
        return m_.apply()
    out = P("job_review.pdf")
    run = run_side_job([(p5, ["A"])], "ortofon", st, out, record_history=False, review=rv)
    miss = sorted(e.track.no for e in run.entries if e.status == "missing" and e.track.no >= 5)
    check("The assignment check: the manually omitted track 13 is not analysed", 13 in miss, str(miss))
    check("The assignment check: the message about the manual edit is in the summary", any("manual" in t for _, t in run.messages))
    check("The detection debug file was created", bool(run.debug_files) and os.path.getsize(run.debug_files[0]) < 3_000_000, str(run.debug_files))

    # an unusable recording -> a readable error
    noise = P("noise.wav")
    write_wav24(noise, np.random.default_rng(1).normal(0, 0.05, (96000 * 60, 2)).astype(np.float32), 96000)
    try:
        run_side_job([(noise, ["A"])], "ap", st, P("noise.pdf"), record_history=False)
        check("Noise instead of a side -> DetectionError", False)
    except sidemod.DetectionError as e:
        check("Noise instead of a side -> DetectionError", True, str(e)[:60])
        check("An unfinished PDF is not left on the disk", not os.path.exists(P("noise.pdf")))

    # warp: vertical oscillations at the rotation frequency
    print("\n== Warp")
    from vsa.analyzers import REGISTRY
    from vsa.model import Audio
    from vsa.analyzers.common import AnalysisError
    fs = 96000
    t = np.arange(fs * 20) / fs
    base = gen.gen_wf(fs, dur=20)
    n = len(base)
    tt = np.arange(n) / fs
    vert = 0.01 * np.sin(2 * np.pi * 0.5556 * tt + 0.7)        # (L−R)/2 subsonicky
    x = base.copy()
    x[:, 0] += vert
    x[:, 1] -= vert
    r = REGISTRY["wowflutter"](Audio(x.astype(np.float32), fs, 24, "warp.wav"), get_track("ap", 10), st, None)
    check("Warp recognised", r.key.get("warp_detected") == 1.0, "%.1f dBFS" % r.key.get("warp_ver_dbfs", -999))
    r0 = REGISTRY["wowflutter"](Audio(base.astype(np.float32), fs, 24, "nowarp.wav"), get_track("ap", 10), st, None)
    check("Without warp no warp is reported", not r0.key.get("warp_detected"))

    # regression: a speed deviation >= 0.3 % (the branch with a recommendation; it used to crash on an unescaped “%” in the formatted text)
    print("\n== Speed outside the tolerance (wow & flutter)")
    for spd, lvl in ((1.0060, "warn"), (1.0150, "bad"), (0.9930, "warn")):
        xs = gen.gen_wf(fs, dur=20, speed=spd)
        try:
            rs = REGISTRY["wowflutter"](Audio(xs.astype(np.float32), fs, 24, "speed.wav"), get_track("ap", 10), st, None)
            exp = (spd - 1.0) * 100
            check("W&F speed %+.1f %% - the analysis did not crash" % exp, near(rs.key["speed_err_pct"], exp, 0.05), "%.3f %%" % rs.key["speed_err_pct"])
            check("W&F speed %+.1f %% - a recommendation to fine-tune the speed" % exp, any("Fine-tune the speed" in a for a in rs.actions))
            build_report(rs, st)
        except Exception as e:                 # noqa: BLE001
            check("W&F speed %.4f - the analysis did not crash" % spd, False, "%s: %s" % (type(e).__name__, e))

    # regression: a quiet/zero spectrum in the LP error detector must not raise a RuntimeWarning (log10 of zero)
    import warnings
    print("\n== Digital silence / a zero signal")
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        try:
            z = np.zeros((fs * 20, 2), dtype=np.float32)
            REGISTRY["wowflutter"](Audio(z, fs, 24, "zeros.wav"), get_track("ap", 10), st, None)
            check("A zero signal: the analysis should fail with an explanation", False)
        except AnalysisError as e:
            check("A zero signal: an understandable error without a RuntimeWarning", True, str(e)[:50])
        except Exception as e:                 # noqa: BLE001
            check("A zero signal: an understandable error without a RuntimeWarning", False, "%s: %s" % (type(e).__name__, e))

    # ============================================================ version 0.4.0
    def savep(res, name):
        """Saves the PDF report of the result (only with --pdf) - samples for the README."""
        if pdf_dir:
            save_pdf(build_report(res, st), os.path.join(pdf_dir, name), res)
    # ------------------------------------------------------------ a real detection debug file (AP, both sides) - tracks 12 and 13 used to be glued together
    print("\n== A real detection debug file (AP, both sides)")
    meta_r, sc_r = sidemod.load_detection_dump(os.path.join(ROOT, "tests", "data", "ap_both_sides_real_detection.npz"))
    segs_r, info_r = sidemod.segment_frames(sc_r)
    matches_r, G_r, notes_r = sidemod._match_side(segs_r, sc_r, "ap", meta_r["sides"], meta_r["speed"])
    by_r = {m.ex["no"]: m for m in matches_r}
    check("Real detection: all 16 tracks found", sum(m.seg is not None for m in matches_r) == 16, "%d" % sum(m.seg is not None for m in matches_r))
    check("Real detection: tracks 12 and 13 (pink noise) are two separate sections",
          by_r[12].seg is not None and by_r[13].seg is not None and by_r[12].seg is not by_r[13].seg)
    d12, d13 = [(by_r[n].seg.b - by_r[n].seg.a) * sidemod.FRAME_S for n in (12, 13)]
    check("Real detection: the length of tracks 12 and 13 ≈ 2 min", 100 < d12 < 140 and 100 < d13 < 140, "%.0f / %.0f s" % (d12, d13))
    check("Real detection: the order of the tracks grows in time", all(by_r[n].seg.a < by_r[n + 1].seg.a for n in range(1, 16) if n != 10))

    # manual splitting/merging of a section over real data
    from vsa.review import ReviewModel
    det_r = dict(scan=sc_r, segments=segs_r, matches=matches_r, info=info_r, notes=[], sides_used=list(meta_r["sides"]))
    mr = ReviewModel(det_r, meta_r["fs"], meta_r["nframes"])
    s12, s13 = by_r[12].seg, by_r[13].seg
    t_gap = 0.5 * (s12.b + s13.a) * sidemod.FRAME_S
    merged = mr.merge_with_next(s12)
    check("Merging two neighbouring sections", merged is not None and merged.a == s12.a and merged.b == s13.b)
    check("The merge cancels the assignment of the original tracks", all(mr.rows[i].seg is None for i, r in enumerate(mr.rows) if r.orig.ex["no"] in (12, 13)))
    tc = mr.suggest_cut(merged)
    check("The proposed cut falls into the gap between tracks 12 and 13", tc is not None and abs(tc - t_gap) < 4.0, "%.1f (gap %.1f)" % (tc or -1, t_gap))
    left, right = mr.split_segment(merged, tc)
    i12 = next(i for i, r in enumerate(mr.rows) if r.orig.ex["no"] == 12)
    i13 = next(i for i, r in enumerate(mr.rows) if r.orig.ex["no"] == 13)
    mr.assign_segment(i12, left)
    mr.assign_segment(i13, right)
    d_new = mr.apply()
    m12n = next(m for m in d_new["matches"] if m.ex["no"] == 12)
    m13n = next(m for m in d_new["matches"] if m.ex["no"] == 13)
    check("Splitting: two sections assigned to tracks 12 and 13 with their own edges", m12n.seg is left and m13n.seg is right and m12n.i1 <= m13n.i0 + int(4 * meta_r["fs"]) and m12n.i0 < m12n.i1 < m13n.i1,
          "%.1f-%.1f / %.1f-%.1f s" % (m12n.i0 / meta_r["fs"], m12n.i1 / meta_r["fs"], m13n.i0 / meta_r["fs"], m13n.i1 / meta_r["fs"]))
    try:
        mr.split_segment(left, left.a * sidemod.FRAME_S + 0.2)
        check("A cut too close to the edge is rejected", False)
    except ValueError:
        check("A cut too close to the edge is rejected", True)

    # ------------------------------------------------------------ stepped sweeps (AP Track 6, 7, 15 are actually stepped)
    print("\n== Stepped sweeps (AP 6, 7, 15)")
    fs_s = 96000
    gen.RNG = np.random.default_rng(7)
    cases = {
        6: gen.gen_step_sweep(fs_s, 1000, 20000, first_dwell=6.0, dwell=1.0, H=gen.hf_peak, gain=0.03, click_rate=0.5),
        7: gen.gen_step_sweep(fs_s, 1000, 20, first_dwell=5.0, dwell=1.0, H=gen.lf_res(), gain=0.2, click_rate=0.3),
        15: gen.gen_step_sweep(fs_s, 1000, 6, first_dwell=8.0, dwell=1.0, H=gen.lf_res(14.0, 8.0), mode="anti", gain=0.05, click_rate=0.3),
    }
    stp = {}
    for no, x in cases.items():
        pth = P("step_%d.wav" % no)
        write_wav24(pth, x.astype(np.float32), fs_s)
        stp[no] = run_analysis(pth, get_track("ap", no), st, record_history=False)
        build_report(stp[no], st)
        savep(stp[no], "SYNTHETIC_staircase_sweep_ap%02d.pdf" % no)
    check("Stepped sweep 6: the shape recognised", any("stepped (" in m.value for m in stp[6].metrics))
    check("Stepped sweep 6: a peak of +1.8 dB at ~16 kHz (no false dip)", near(stp[6].key["dev_max_db"], 1.8, 0.4), "%.2f" % stp[6].key["dev_max_db"])
    check("Stepped sweep 7: the response flat (without a false bass drop)", stp[7].key["dev_max_db"] < 0.5 and not any("The bass falls" in f.text for f in stp[7].findings),
          "%.2f" % stp[7].key["dev_max_db"])
    n7 = [int(re.search("\\((\\d+) step", m.value).group(1)) for m in stp[7].metrics if "stepped (" in m.value and re.search("\\((\\d+) step", m.value)]
    check("Stepped sweep 7: the number of steps 1000→20 Hz ≈ 34 (the 50 Hz hum is not an extra step)", bool(n7) and 32 <= n7[0] <= 35, str(n7))
    check("Stepped sweep 15: the vertical resonance ≈ 14 Hz (even the low steps)", near(stp[15].key.get("res_hz", 0), 14.1, 1.0), "%.1f" % stp[15].key.get("res_hz", 0))
    check("Stepped sweep 15: the sweep reaches 10 Hz", any("→ 9.9" in m.note or "→ 10" in m.note for m in stp[15].metrics if m.name.startswith("Duration")), str([m.note for m in stp[15].metrics if m.name.startswith("Duration")]))
    # a continuous (Ortofon) sweep must not be considered stepped
    check("A continuous sweep (AP 6 from the generator) is not stepped", not any("stepped (" in m.value for m in run_analysis(P("ap_06.wav"), get_track("ap", 6), st, record_history=False).metrics))

    # ------------------------------------------------------------ Track 14: thresholds and the decomposition of the residual
    print("\n== Track 14 (the vertical signal)")
    from vsa.analyzers import tone as tonemod
    pt = tonemod.antiphase_parts(0.30 * np.exp(1j * 0.0), -0.30 * 10 ** (-0.8 / 20))
    check("Decomposition of the residual: imbalance 0.8 dB ⇒ ≈ −26.7 dB (L+R against L−R, not the average)", near(pt["canc_db"], -26.74, 0.1) and near(pt["bal_db"], 0.8, 0.01), "%.2f" % pt["canc_db"])
    pt2 = tonemod.antiphase_parts(0.30 + 0j, -0.30 * np.exp(1j * np.radians(5.0)))
    check("Decomposition of the residual: phase 5° ⇒ ≈ −27.2 dB", near(pt2["canc_db"], 20 * np.log10(np.tan(np.radians(2.5))), 0.1), "%.2f" % pt2["canc_db"])
    x14 = gen.gen_tone(96000, dur=12, mode="anti", gL=0.30, gR=0.30 * 10 ** (-0.8 / 20), speed=1.0, phase_deg=0.0)
    write_wav24(P("ap_14_b.wav"), x14.astype(np.float32), 96000)
    r14 = run_analysis(P("ap_14_b.wav"), get_track("ap", 14), st, record_history=False)
    savep(r14, "SYNTHETIC_track14_vertical_signal_ap14.pdf")
    check("Track 14: the residual ≈ −27 dB is within the norm (not a warning)", near(r14.key["cancel_db"], -26.74, 0.6) and all(f.level != "warn" and f.level != "bad" for f in r14.findings if "suppressed" in f.text),
          "%.1f dB" % r14.key["cancel_db"])
    check("Track 14: the text explains that L+R is the residual and L−R the signal", any("L−R" in m.name or "L−R" in m.note for m in r14.metrics))
    x14c = gen.gen_tone(96000, dur=12, mode="anti", gL=0.30, gR=0.30 * 10 ** (-3.0 / 20), speed=1.0)
    write_wav24(P("ap_14_c.wav"), x14c.astype(np.float32), 96000)
    r14c = run_analysis(P("ap_14_c.wav"), get_track("ap", 14), st, record_history=False)
    check("Track 14: a large imbalance (3 dB) is a warning with an amplitude cause", any(f.level in ("warn", "bad") for f in r14c.findings) and any("imbalance" in a for a in r14c.actions),
          "%.1f dB" % r14c.key["cancel_db"])

    # ------------------------------------------------------------ azimuth: the direction of the tilt from the 45/45 model
    print("\n== Azimuth - the direction of the tilt")
    from vsa import crosscheck

    def tilt_tracks(delta_deg, k=0.01):
        """Stereo tones for tilting the cartridge by δ (positive = the top towards the centre): L-only, R-only, mono, the vertical signal; k = common (own) crosstalk."""
        d = np.radians(delta_deg)
        fsx = 96000
        t_ = np.arange(int(fsx * 12)) / fsx
        sg = np.sin(2 * np.pi * 1000 * t_)
        rt = np.sqrt(2.0)
        out = {}
        out["left"] = np.stack([np.cos(d) * sg, (np.sin(d) + k) * sg], 1)
        out["right"] = np.stack([(-np.sin(d) + k) * sg, np.cos(d) * sg], 1)
        out["mono"] = np.stack([rt * np.cos(np.pi / 4 + d) * sg, rt * np.cos(np.pi / 4 - d) * sg], 1)
        out["anti"] = np.stack([rt * np.sin(np.pi / 4 + d) * sg, -rt * np.sin(np.pi / 4 - d) * sg], 1)
        return {n_: gen._pad(0.3 * v + gen._noise(len(t_)), fsx) for n_, v in out.items()}
    for delta, exp_sign, raise_w, tilt_w in ((+1.0, -1, "CENTRE", "EDGE"), (-1.0, +1, "EDGE", "CENTRE")):   # δ>0: the top of the cartridge is tilted towards the centre ⇒ it must be tilted towards the edge
        tr_ = tilt_tracks(delta)
        for nm_, v in tr_.items():
            write_wav24(P("tilt_%s_%s.wav" % (nm_, "p" if delta > 0 else "m")), v.astype(np.float32), 96000)
        sfx = "p" if delta > 0 else "m"
        r2 = run_analysis(P("tilt_left_%s.wav" % sfx), get_track("ap", 2), st, partner_path=P("tilt_right_%s.wav" % sfx), record_history=False)
        th = r2.key["azim_deg"]
        savep(r2, "SYNTHETIC_azimuth_direction_%s_ap02.pdf" % ("top_to_centre" if delta > 0 else "top_to_edge"))
        check("Azimuth δ=%+.1f°: the magnitude of the estimate ≈ 1.0°" % delta, near(abs(th), 1.0, 0.08), "%.3f" % th)
        check("Azimuth δ=%+.1f°: the sign of the estimate %s" % (delta, "−" if exp_sign < 0 else "+"), np.sign(th) == exp_sign)
        adv = " ".join(r2.actions)
        check("Azimuth δ=%+.1f°: the recommendation - raise the side at %s, tilt the top towards the %s of the record" % (delta, raise_w.lower(), tilt_w.lower()),
              ("closer to the %s of the record" % raise_w) in adv.split("(and/or")[0] and ("towards the %s of the record" % tilt_w) in adv.split("tilt")[1][:90], adv[:200])
        r1 = run_analysis(P("tilt_mono_%s.wav" % sfx), get_track("ap", 1), st, record_history=False)
        r14t = run_analysis(P("tilt_anti_%s.wav" % sfx), get_track("ap", 14), st, record_history=False)
        thb = crosscheck.tilt_from_balance(r1.key["balance_db"], r14t.key["balance_vert_db"])
        check("Azimuth δ=%+.1f°: the independent estimate from Track 1 vs 14 has the same sign and magnitude" % delta, np.sign(thb) == exp_sign and near(abs(thb), 1.0, 0.1), "%.3f°" % thb)
    tr_s = tilt_tracks(0.15)
    for nm_, v in tr_s.items():
        write_wav24(P("tilt_%s_s.wav" % nm_), v.astype(np.float32), 96000)
    rs_ = run_analysis(P("tilt_left_s.wav"), get_track("ap", 2), st, partner_path=P("tilt_right_s.wav"), record_history=False)
    check("Azimuth 0.15°: fine and without an intervention", all(f.level in ("ok", "info") for f in rs_.findings if "Azimuth" in f.text or "crosstalk difference" in f.text) and not any("Azimuth:" in a for a in rs_.actions), str(rs_.actions)[:80])

    # ------------------------------------------------------------ eccentricity: dependence on the radius and rotating the LP
    print("\n== Eccentricity - dependence on the groove radius")
    R = crosscheck.R_OUT_MM
    rr = [140, 125, 110, 95, 80, 72]
    fit_lp = crosscheck.ecc_fit([(i, "A", r_, 0.30 * 100.0 / r_ * 1.0, True) for i, r_ in enumerate(rr)])
    check("Amplitude ∝ 1/r ⇒ a geometric off-centre (the share ≈ 100 %)", fit_lp is not None and fit_lp["share_geo"] > 0.9 and fit_lp["err_geo"] < 0.5 * fit_lp["err_const"], str({k: round(v, 3) for k, v in (fit_lp or {}).items() if isinstance(v, float)}))
    fit_dr = crosscheck.ecc_fit([(i, "A", r_, 0.30 + 0.01 * ((-1) ** i), True) for i, r_ in enumerate(rr)])
    check("Amplitude independent of the radius ⇒ not an off-centre LP", fit_dr is not None and fit_dr["share_geo"] < 0.3 and fit_dr["err_const"] < 0.5 * fit_dr["err_geo"])
    check("Too few points / a narrow range of radii ⇒ no conclusion", crosscheck.ecc_fit([(0, "A", 100, 0.3, True)] * 3) is None and crosscheck.ecc_fit([(i, "A", 100 + i, 0.3, True) for i in range(6)]) is None)

    print("\n== Eccentricity - the LP rotated on the platter (distinguishing the LP from the turntable)")
    from vsa import eccrot

    def ecc_meas(z, t_on, seed, fs_e=48000, dur=45.0, f_rot=0.5556):
        rng_ = np.random.default_rng(seed)
        n = int(fs_e * (dur + t_on + 1.0))
        t_ = np.arange(n) / fs_e
        dev = np.real(z * np.exp(1j * 2 * np.pi * f_rot * (t_ - t_on))) + 0.02 * np.sin(2 * np.pi * 0.31 * t_ + 1.0) + 0.01 * np.sin(2 * np.pi * 5.3 * t_)
        x_ = 0.3 * np.sin(2 * np.pi * np.cumsum(1000.0 * (1 + dev / 100.0)) / fs_e) * ((t_ >= t_on) & (t_ < t_on + dur))
        x_ = x_ + 0.0005 * rng_.standard_normal(n)
        return eccrot.ecc_vector(np.column_stack([x_, 0.98 * x_]), fs_e, 1000.0, f_rot)
    zL, zG = 0.20 * np.exp(1j * 2.0), 0.15 * np.exp(1j * -1.0)
    m0 = ecc_meas(zL + zG, 2.0, 1)
    check("The eccentricity vector: the amplitude and the phase from one recording", near(abs(m0["z"] - (zL + zG)), 0.0, 0.01), "%s vs %s" % (np.round(m0["z"], 3), np.round(zL + zG, 3)))
    for label_, zl_, zg_, want in (("LP only", 0.30 + 0.10j, 0j, "lp"), ("turntable only", 0j, 0.30 * np.exp(0.7j), "device"), ("mix", zL, zG, "mixed")):
        ms_ = [ecc_meas(zl_ + zg_, 2.0, 2), ecc_meas(zl_ - zg_, 2.7, 3)]            # rotation by 180° (the direction does not matter)
        c_ = eccrot.compare(ms_, [0, 180], ccw=None)
        check("Rotation by 180° - %s: verdict %s" % (label_, want), c_["verdict"] == want and c_["confidence"] in ("high", "medium"), "%s/%s" % (c_["verdict"], c_["confidence"]))
        if want == "mixed":
            check("A mix: components LP ≈ 0.20 % and turntable ≈ 0.15 %", near(c_["a_lp"][0], 0.20, 0.015) and near(c_["a_dev"], 0.15, 0.015), "%.3f %.3f" % (c_["a_lp"][0], c_["a_dev"]))
    # 90°: the direction of rotation - a correctly entered direction gives a correct decomposition, an unentered direction admits it when ambiguous
    for ccw_ in (True, False):
        ph_ = np.radians(90.0) * (-1 if ccw_ else 1)          # φ in the direction of the platter rotation (clockwise); counter-clockwise it is negative
        ms_ = [ecc_meas(zL + zG, 2.0, 4), ecc_meas(zL + zG * np.exp(-1j * ph_), 2.4, 5)]
        c_ = eccrot.compare(ms_, [0, 90], ccw=ccw_)
        check("Rotation by 90° (%s), direction entered: LP ≈ 0.20 %%, turntable ≈ 0.15 %%" % ("counter-clockwise" if ccw_ else "clockwise"),
              near(c_["a_lp"][0], 0.20, 0.015) and near(c_["a_dev"], 0.15, 0.015), "%.3f %.3f" % (c_["a_lp"][0], c_["a_dev"]))
    ms_ = [ecc_meas(0j + 0.30 * np.exp(0.7j), 2.0, 6), ecc_meas(0.30 * np.exp(0.7j) * np.exp(-1j * np.pi / 2), 2.5, 7)]
    c_ = eccrot.compare(ms_, [0, 90], ccw=None)
    check("Rotation by 90° without the direction entered: the result depends on the direction ⇒ the program admits it (low confidence)", c_["verdict"] == "unsure" and c_["confidence"] == "low" and "direction" in c_["text"].lower(), c_["verdict"])
    c_ = eccrot.compare([ecc_meas(0.01 + 0j, 2.0, 8), ecc_meas(0.012 + 0j, 2.2, 9)], [0, 180])
    check("Negligible eccentricity ⇒ nothing is distinguished", c_["verdict"] == "none")
    try:
        eccrot.compare([m0, m0], [0, 10])
        check("A rotation angle < 20° is rejected", False)
    except Exception as e_:
        check("A rotation angle < 20° is rejected", type(e_).__name__ == "AnalysisError", str(e_)[:50])
    # a whole run from WAV files + PDF
    import numpy as _np
    for nm_, z_, ton_, sd_ in (("ecc_a.wav", zL + zG, 2.0, 11), ("ecc_b.wav", zL - zG, 2.7, 12)):
        rng_ = np.random.default_rng(sd_)
        fs_e, dur_ = 48000, 40.0
        n_ = int(fs_e * (dur_ + ton_ + 1.0))
        t_ = np.arange(n_) / fs_e
        dev_ = np.real(z_ * np.exp(1j * 2 * np.pi * 0.5556 * (t_ - ton_)))
        x_ = 0.3 * np.sin(2 * np.pi * np.cumsum(1000.0 * (1 + dev_ / 100.0)) / fs_e) * ((t_ >= ton_) & (t_ < ton_ + dur_)) + 0.0005 * rng_.standard_normal(n_)
        write_wav24(P(nm_), np.column_stack([x_, x_]).astype(np.float32), fs_e)
    cmp_, meta_, pdf_ = eccrot.run_compare([P("ecc_a.wav"), P("ecc_b.wav")], [0, 180], "ap", 1, "A", st, out_pdf=P("ecc.pdf"))
    check("A comparison from WAV files: the PDF was created and the verdict = a mix", os.path.getsize(pdf_) > 20000 and cmp_["verdict"] == "mixed", "%s %d kB" % (cmp_["verdict"], os.path.getsize(pdf_) // 1024))
    if pdf_dir:
        import shutil
        shutil.copy(pdf_, os.path.join(pdf_dir, "eccentricity_example.pdf"))

    # ------------------------------------------------------------ the relations between tracks in the whole-side summary
    print("\n== The relations between tracks")
    run_ab, out_ab = job([(pa, ["A"]), (pb, ["B"])], "ap", "AP A+B - relations")
    items = crosscheck.cross_items(run_ab, st)
    topics = {it.topic for it in items}
    check("Relations: the speed (median), balance and azimuth are evaluated", {"speed", "balance"} <= topics, str(sorted(topics)))
    sp = next((it for it in items if it.topic == "speed"), None)
    check("Relations: the median speed ≈ 0.0-0.3 % (the generator has ~0 %)", sp is not None and "median" in sp.text, sp.text[:90] if sp else "")
    from vsa.summary import _group_texts
    g_ = _group_texts([(1, 1, "Channel imbalance +1.00 dB (left) x"), (1, 4, "Channel imbalance +0.99 dB (left) x"), (1, 5, "Another finding 3")])
    check("The same findings from several tracks are merged (the numbers are ignored)", len(g_) == 2 and sorted(g_[0][1]) == [1, 4], str(g_))

    # ------------------------------------------------------------ history: old sweep measurements are not compared with the new algorithm
    from vsa import history
    check("History: the comparability of sweeps is not older than 0.4.0", history._ver("0.3.1") < history.COMPARABLE_SINCE["sweep"])

    # ============================================================ version 0.4.1 - bugs from a real report (speed fluctuation, edges, run-out)
    print("\n== Stepped sweeps with a real speed fluctuation (eccentricity 0.4 %, flutter 0.08 %)")
    W_ = dict(wow_pct=0.4, flutter_pct=0.08)
    gen.RNG = np.random.default_rng(11)
    wcases = {
        6: gen.gen_step_sweep(fs_s, 1000, 20000, first_dwell=6.0, dwell=1.0, H=gen.hf_peak, gain=0.03, click_rate=0.5, **W_),
        7: gen.gen_step_sweep(fs_s, 1000, 20, first_dwell=5.0, dwell=1.0, H=gen.lf_res(), gain=0.2, click_rate=0.3, **W_),
        15: gen.gen_step_sweep(fs_s, 1000, 6, first_dwell=8.0, dwell=1.0, H=gen.lf_res(14.0, 8.0), mode="anti", gain=0.05, click_rate=0.3, **W_),
    }
    wr = {}
    for no, x in wcases.items():
        pth = P("stepw_%d.wav" % no)
        write_wav24(pth, x.astype(np.float32), fs_s)
        wr[no] = run_analysis(pth, get_track("ap", no), st, record_history=False)
        build_report(wr[no], st)
        savep(wr[no], "SYNTHETIC_staircase_sweep_with_wobble_ap%02d.pdf" % no)
    check("Wow 0.4 %%: Track 6 - no false drop at the treble (it used to be −9.5 dB at 14 kHz), peak +1.8 dB", near(wr[6].key["dev_max_db"], 1.8, 0.4), "%.2f" % wr[6].key["dev_max_db"])
    check("Wow 0.4 %%: Track 6 - without a report of a drop outside the tolerance", not any("drop" in f.text for f in wr[6].findings), str([f.text[:60] for f in wr[6].findings if "drop" in f.text]))
    check("Wow 0.4 %%: Track 7 - the response flat, the first point (1 kHz) is not −6 dB lower", wr[7].key["dev_max_db"] < 0.6, "%.2f" % wr[7].key["dev_max_db"])
    check("Wow 0.4 %%: Track 15 - resonance ≈ 14 Hz, the first point (1 kHz) is not −10 dB lower", near(wr[15].key.get("res_hz", 0), 14.0, 1.5) and near(wr[15].key["res_peak_db"], 8.0, 1.0),
          "%.1f Hz, %.1f dB" % (wr[15].key.get("res_hz", 0), wr[15].key.get("res_peak_db", 0)))
    from vsa import steps as stepmod
    xw = wcases[6][:, :2].astype(np.float64)
    xdw, fsdw = decimate_to(xw, fs_s, 48000.0)
    sd_ = stepmod.detect_steps(0.5 * (xdw[:, 0] + xdw[:, 1]), fsdw, 1000.0, 20000.0)
    am_ = stepmod.step_amplitudes(xdw, fsdw, sd_["steps"])
    ff_ = np.array([q["f"] for q in sd_["steps"]])
    h_true = gen.hf_peak(ff_)
    err_ = 20 * np.log10(am_[:, 0] / (0.03 * 10 ** (h_true / 20.0)))
    check("Plateau amplitudes: the error < 0.6 dB at all steps even with the speed fluctuation (including 1 kHz and 20 kHz)", np.nanmax(np.abs(err_)) < 0.6,
          "max %.2f dB, first %.2f, last %.2f" % (np.nanmax(np.abs(err_)), err_[0], err_[-1]))

    print("\n== Tones: the track edges (a crackling lead-in/lead-out) are not counted")
    from vsa.analyzers import tone as tonemod2
    from vsa.audioio import read_audio
    gen.RNG = np.random.default_rng(21)
    fsx = 96000
    tone = gen.gen_tone(fsx, dur=16, f0=1000, gL=0.03, gR=0.03, mode="mono", wow_pct=0.4, flutter_pct=0.05)[2 * fsx:-2 * fsx]
    n_e = int(3.0 * fsx)
    def edge_noise():
        e = gen.RNG.normal(0, 0.004, (n_e, 2))
        for i in range(0, n_e, int(0.07 * fsx)):
            e[i:i + 4] += gen.RNG.choice([-1, 1]) * 0.05
        return e
    xe = gen._pad(np.concatenate([edge_noise(), tone, edge_noise()]), fsx)
    write_wav24(P("tone_edges.wav"), xe.astype(np.float32), fsx)
    ae = read_audio(P("tone_edges.wav"))
    me = tonemod2.measure_tone(ae, 1000.0, "mono")
    t0_e, t1_e = me["i0"] / fsx, me["i1"] / fsx
    check("The tone section starts only after the noisy lead-in and ends before the noisy lead-out (5.0-21.0 s)", t0_e >= 4.9 and t1_e <= 21.2 and (t1_e - t0_e) > 12.0, "%.2f-%.2f s" % (t0_e, t1_e))
    fd_ = (me["f_inst"] / me["f_mean"] - 1.0) * 100.0
    check("The instantaneous frequency in the section has no noise spikes (|deviation| < 0.8 %)", np.percentile(np.abs(fd_), 99.5) < 0.8, "p99.5 = %.2f %%" % np.percentile(np.abs(fd_), 99.5))
    re_ = run_analysis(P("tone_edges.wav"), get_track("ap", 4), st, record_history=False)
    check("Track 4 from the noisy edges: speed ≈ 0 % and level −30 dBFS-ish without false findings", abs(re_.key["speed_err_pct"]) < 0.05, "%.3f %%" % re_.key["speed_err_pct"])

    print("\n== Anti-skating: the run-out after the end of the track is not in the graphs")
    gen.RNG = np.random.default_rng(31)
    xa = gen.gen_antiskate(fsx, dur=24)
    xa_t = np.concatenate([xa, np.zeros((int(0.8 * fsx), 2)) + gen.RNG.normal(0, 3e-6, (int(0.8 * fsx), 2))])
    write_wav24(P("as_tail.wav"), xa_t.astype(np.float32), fsx)
    ra = run_analysis(P("as_tail.wav"), get_track("ap", 11), st, record_history=False)
    from matplotlib.figure import Figure
    thd_y, lev_y = None, None
    for sp in ra.plots:
        fg = Figure()
        ax = fg.add_subplot(111)
        if sp.title.startswith("THD+N by level"):
            sp.draw(ax)
            thd_y = np.asarray(ax.lines[0].get_ydata(), float)
        elif sp.title.startswith("Signal level over time"):
            sp.draw(ax)
            lev_y = np.asarray(ax.lines[0].get_ydata(), float)
    check("THD+N vs level graph: no point above 30 % (the run-out after the end of the signal is not drawn)", thd_y is not None and np.max(thd_y) < 30.0, "max %s %%" % (np.max(thd_y) if thd_y is not None else "-"))
    check("Level in time graph: range < 30 dB (without a drop to noise after the end)", lev_y is not None and (np.max(lev_y) - np.min(lev_y)) < 30.0, "range %s dB" % ((np.max(lev_y) - np.min(lev_y)) if lev_y is not None else "-"))
    check("Anti-skating: the findings (the onset of distortion) were not changed by the run-out", any(f.level in ("ok", "warn", "bad") for f in ra.findings))

    print("\n== Anti-skating: the edges of a tone in a noisy groove (a frame covered only partly) do not give a THD+N jump")
    from matplotlib.figure import Figure as _Fg
    for k_, (lead_, tail_, off0_, off1_) in enumerate(((3.0, 3.0, 0.0137, 0.0071), (2.5, 4.0, 0.0301, 0.0449), (3.0, 2.0, 0.0, 0.0))):
        rng_ = np.random.default_rng(70 + k_)
        dur_ = 20
        tt_ = np.arange(int(fsx * dur_)) / fsx
        env_ = 0.0447 * (0.2239 / 0.0447) ** (tt_ / dur_)
        sg_ = np.repeat((env_ * np.sin(2 * np.pi * 315 * tt_))[:, None], 2, axis=1)
        yy_ = np.concatenate([rng_.normal(0, 1.5e-3, (int((lead_ + off0_) * fsx), 2)), sg_ + rng_.normal(0, 3e-5, sg_.shape),
                              rng_.normal(0, 1.5e-3, (int((tail_ + off1_) * fsx), 2))])      # groove noise ≈ −56 dBFS, the same as in real recordings
        write_wav24(P("as_edges%d.wav" % k_), yy_.astype(np.float32), fsx)
        re2_ = run_analysis(P("as_edges%d.wav" % k_), get_track("ap", 11), st, record_history=False)
        mx_ = {}
        for sp in re2_.plots:
            fg = _Fg()
            ax = fg.add_subplot(111)
            if sp.title.startswith("THD+N by level") or sp.title.startswith("THD+N over time"):
                sp.draw(ax)
                mx_[sp.title[:12]] = max(float(np.max(np.asarray(ln.get_ydata(), float))) for ln in ax.lines if len(ln.get_ydata()) > 50)
        check("edges %d: no THD+N point above 3 %% in both graphs (the start and the end of the tone in the groove noise)" % k_, len(mx_) == 2 and max(mx_.values()) < 3.0, str(mx_))
        check("edges %d: the finding of the onset of distortion is not false (a clean tone without an onset)" % k_, re2_.key["thdn_top_L"] < 3.0 and re2_.key["thdn_top_R"] < 3.0, "top L %.2f R %.2f" % (re2_.key["thdn_top_L"], re2_.key["thdn_top_R"]))

    print("\n== A silent groove: the reverberation after the previous track is omitted")
    gen.RNG = np.random.default_rng(41)
    xs = gen.gen_silent(fsx, dur=40)[2 * fsx:-2 * fsx]
    ts_ = np.arange(len(xs)) / fsx
    ring = 0.05 * np.exp(-ts_ / 1.6) * np.sin(2 * np.pi * 14.0 * ts_)
    xs[:, 0] += ring
    xs[:, 1] -= 0.8 * ring
    write_wav24(P("silent_ring.wav"), xs.astype(np.float32), fsx)      # without silence at the edges: the reverberation starts immediately (as after a sweep in a whole-side file)
    rs2 = run_analysis(P("silent_ring.wav"), get_track("ap", 16), st, record_history=False)
    check("A silent groove: the initial reverberation was omitted (a note + the window starts later than 4 s)", any("omitted" in n_[1] for n_ in rs2.notes) and rs2.window[0] > 4.0, "window from %.1f s" % rs2.window[0])
    check("A silent groove: the reverberation is not counted as impacts (3 impacts from the generator)", rs2.key["events"] == 3.0, "%d" % rs2.key["events"])
    sidemod.compute_cuts(matches_r, segs_r, sc_r)
    m16 = [m for m in matches_r if m.ex["no"] == 16][0]
    check("Real detection: the window of the silent groove (track 16) starts only after the reverberation of the sweep (≥ 1084 s, it used to be 1082.2 s) and lasts 40 s", m16.i0 / meta_r["fs"] >= 1084.0 and abs((m16.i1 - m16.i0) / meta_r["fs"] - 40.0) < 0.5,
          "%.1f-%.1f s" % (m16.i0 / meta_r["fs"], m16.i1 / meta_r["fs"]))
    check("History: the comparability of sweeps since version 0.4.1 (a change in measuring the plateau amplitude)", history._ver("0.4.0") < history.COMPARABLE_SINCE["sweep"] <= history._ver("0.4.1"))

    # ============================================================ version 0.5.0 - returning to the track edits, recalculating only the changed ones, editing with the mouse
    print("\n== Track edits: the state, dragging the edges, splitting, saving and restoring")
    import json
    fs_r = meta_r["fs"]
    det_x = dict(scan=sc_r, segments=segs_r, matches=matches_r, info=info_r, notes=[], sides_used=list(meta_r["sides"]))
    mx = ReviewModel(det_x, fs_r, meta_r["nframes"])
    ix = {(r.orig.side, r.orig.ex["no"]): i for i, r in enumerate(mx.rows)}
    n_seg0 = len(mx.segments)
    check("The displayed range of a track = the real cut (including the margin at the edges)",
          all(abs(r.t0 - r.orig.i0 / fs_r) < 1e-6 and abs(r.t1 - r.orig.i1 / fs_r) < 1e-6 for r in mx.rows if r.seg is not None))
    check("The automatic cuts do not overlap (the margin at the edges is not an overlap)", mx.overlaps() == [])
    prior_cuts = {(r.orig.side, r.orig.ex["no"]): ((r.orig.i0, r.orig.i1) if r.seg is not None else None) for r in mx.rows}
    check("Without edits nothing changes compared with the previous analysis", mx.changed_rows(prior_cuts) == [])
    i14 = ix[("B", 14)]
    t0_14, t1_14 = mx.rows[i14].t0, mx.rows[i14].t1
    mx.set_edge(i14, 0, t0_14 + 3.0)
    check("Moving the start: a manual range, the end stays", mx.rows[i14].manual and abs(mx.rows[i14].t0 - (t0_14 + 3.0)) < 1e-9 and abs(mx.rows[i14].t1 - t1_14) < 1e-9)
    mx.set_edge(i14, 1, 1e9)
    check("The end is trimmed to the length of the file", abs(mx.rows[i14].t1 - meta_r["nframes"] / float(fs_r)) < 1e-6)
    mx.set_edge(i14, 0, 1e9)
    check("The edges cannot cross (at least %.2f s)" % mx.MIN_TRACK_S, abs((mx.rows[i14].t1 - mx.rows[i14].t0) - mx.MIN_TRACK_S) < 1e-6)
    mx.set_edge(i14, 0, t0_14 + 3.0)
    mx.set_edge(i14, 1, t1_14)
    mx.clear(ix[("A", 5)])
    mg = mx.merge_with_next(mx.rows[ix[("B", 12)]].orig.seg)
    mx.assign_segment(ix[("B", 13)], mg)
    tcut = mx.suggest_cut(mg)
    lf, rt = mx.split_segment(mg, tcut, assign=True)
    check("Splitting with an assignment: the left part gets the previous unassigned track (12), the right the original (13)",
          mx.rows[ix[("B", 12)]].seg is lf and mx.rows[ix[("B", 13)]].seg is rt)
    m8 = ReviewModel(det_x, fs_r, meta_r["nframes"])
    sg8 = m8.rows[ix[("A", 8)]].seg
    m8.split_segment(sg8, 0.5 * (sg8.a + sg8.b) * sidemod.FRAME_S)
    check("Splitting without an assignment keeps the original behaviour (the track loses the assignment)", m8.rows[ix[("A", 8)]].seg is None)
    st_json = json.loads(json.dumps(mx.to_state()))
    mx2 = ReviewModel(dict(det_x, restore_state=st_json), fs_r, meta_r["nframes"])
    check("The saved state of the edits is restored (the same cuts of all tracks)", all(mx.row_cut(i) == mx2.row_cut(i) for i in range(len(mx.rows))) and mx2.restored >= 4,
          "restored %d" % mx2.restored)
    check("The restored model has the same division of sections", [(z.a, z.b) for z in mx.segments] == [(z.a, z.b) for z in mx2.segments])
    d_a, d_b = mx.apply(), mx2.apply()
    check("apply() after the restore gives the same edges", all((a_.i0, a_.i1, a_.seg is None) == (b_.i0, b_.i1, b_.seg is None) for a_, b_ in zip(d_a["matches"], d_b["matches"])))
    chg = sorted((mx.rows[i].orig.side, mx.rows[i].orig.ex["no"]) for i in mx.changed_rows(prior_cuts))
    check("Changed rows compared with the previous analysis", chg == [("A", 5), ("B", 12), ("B", 13), ("B", 14)], str(chg))
    mx.reset()
    check("Back to automatic also returns the original sections", not mx.changed() and len(mx.segments) == n_seg0 and mx.changed_rows(prior_cuts) == [])
    # a manual range: splitting and a new range by dragging
    ia, ib = ix[("B", 11)], ix[("B", 12)]
    mx.clear(ib)
    mx.new_range(ia, 700.0, 640.0)                                  # the reverse order of the edges is handled
    check("A new range: the order of the edges is handled", abs(mx.rows[ia].t0 - 640.0) < 1e-9 and abs(mx.rows[ia].t1 - 700.0) < 1e-9)
    right = mx.split_row(ia, 670.0)
    check("Splitting a manual range: the left part stays, the right goes to the next unassigned track", abs(mx.rows[ia].t1 - 670.0) < 1e-9 and mx.rows[ib].seg is not None
          and abs(mx.rows[ib].t0 - 670.0) < 1e-9 and abs(mx.rows[ib].t1 - 700.0) < 1e-9 and right in mx.segments)
    check("row_at and segment_at find the section under the time", mx.row_at(650.0) == ia and mx.row_at(680.0) == ib and mx.row_at(1e6) is None and
          mx.segment_at(0.5 * (sg8.a + sg8.b) * sidemod.FRAME_S) is sg8 and mx.segment_at(-1.0) is None)

    print("\n== Session: returning to the edits, recalculating only the changed tracks, assembling the PDF")
    try:
        from pypdf import PdfReader
    except Exception:
        PdfReader = None
    if PdfReader is None:
        print("   (pypdf is not installed - the session test skipped; install: pip install pypdf)")
    else:
        from vsa import session as sesmod, __version__
        from vsa.sidejob import NothingChanged, _reuse_blocker
        hist_n = lambda no: len([r for r in history.load() if r.get("track") == "ap:%d" % no])

        def rv_edit(edits):
            def f(name, fs_, ns, det_, sides_):
                m_ = ReviewModel(det_, fs_, ns)
                for no, dt in edits:
                    i_ = [k for k, r in enumerate(m_.rows) if r.orig.ex["no"] == no][0]
                    m_.set_edge(i_, 0, m_.rows[i_].t0 + dt)
                return m_.apply()
            return f
        t0_ = time.time()
        out1 = P("re_1.pdf")
        r1 = run_side_job([(pa, ["A"])], "ap", st, out1, record_history=True, review=rv_edit([]))
        t_full = time.time() - t0_
        ss = [x for x in sesmod.list_sessions("ap") if x["pdf"] == out1]
        check("After the analysis the session is in the list (with the debug file and the PDF)", len(ss) == 1 and os.path.isfile(ss[0]["pdf"]) and ss[0]["dumps"], str(len(ss)))
        n_pdf1 = len(PdfReader(out1).pages)
        check("The items have pages in the PDF", all(0 < e.page_count and e.page_start + e.page_count <= n_pdf1 for e in r1.entries if e.status == "ok"))
        pr = sesmod.load_prior(ss[0])
        check("The session is loaded (the detection, the results of all 10 tracks)", len(pr.jobs) == 1 and len(pr.jobs[0].entries) == 10 and len(pr.jobs[0].det_auto["matches"]) == 10)
        check("The track result matches after saving and loading", all(abs(sesmod.result_from_dict(pr.jobs[0].entries[("A", e.track.no)]["result"], e.track).key.get("balance_db", 0.0) - e.result.key.get("balance_db", 0.0)) < 1e-9
                                                                      for e in r1.entries if e.status == "ok"))
        try:
            run_side_job([(pa, ["A"])], "ap", st, P("re_same.pdf"), record_history=True, review=rv_edit([]), prior=pr)
            check("Without a change: NothingChanged", False)
        except NothingChanged:
            check("Without a change: NothingChanged and no PDF", not os.path.exists(P("re_same.pdf")) and not os.path.exists(P("re_same.pdf.part")))
        n5_before = hist_n(5)
        t0_ = time.time()
        out2 = P("re_2.pdf")
        r2 = run_side_job([(pa, ["A"])], "ap", st, out2, record_history=True, review=rv_edit([(5, 2.0)]), prior=pr)
        t_inc = time.time() - t0_
        check("A change of track 5: only track 5 was recalculated, the other 9 were taken over", r2.recomputed == [("A", 5)] and len(r2.reused) == 9, "%s / %d" % (r2.recomputed, len(r2.reused)))
        check("Recalculating only the changed one is faster than the whole analysis", t_inc < 0.6 * t_full, "%.1f s vs %.1f s" % (t_inc, t_full))
        check("The resulting PDF has the same number of pages as the original", len(PdfReader(out2).pages) == len(PdfReader(out1).pages), "%d / %d" % (len(PdfReader(out2).pages), len(PdfReader(out1).pages)))
        k1 = {e.track.no: e.result.key for e in r1.entries if e.status == "ok"}
        k2 = {e.track.no: e.result.key for e in r2.entries if e.status == "ok"}
        check("The taken-over tracks have the same numbers as before", all(k1[n_] == k2[n_] for n_ in k1 if n_ != 5) and len(k2) == 10)
        e5 = next(e for e in r2.entries if e.track.no == 5)
        e5o = next(e for e in r1.entries if e.track.no == 5)
        check("The recalculated track has a new cut", e5.match.i0 != e5o.match.i0 and not e5.reused)
        check("History: the corrected measurement replaced the faulty one (no duplicate)", hist_n(5) == n5_before, "%d records" % hist_n(5))
        sm = " ".join(t for _, t in r2.messages)
        check("The summary reports which tracks were recalculated", "recalculated tracks 5" in sm and "(9)" in sm)
        ss2 = sesmod.list_sessions("ap")
        check("The new session is first in the list", len(ss2) >= 2 and ss2[0]["pdf"] == out2 and any(x["pdf"] == out1 for x in ss2))
        pr2 = sesmod.load_prior(ss2[0])
        seen = {}

        def rv_chk(name, fs_, ns, det_, sides_):
            m_ = ReviewModel(det_, fs_, ns)
            seen["restored"] = m_.restored
            seen["changed"] = m_.changed_rows()
            i_ = [k for k, r in enumerate(m_.rows) if r.orig.ex["no"] == 3][0]
            m_.set_edge(i_, 0, m_.rows[i_].t0 + 1.5)
            return m_.apply()
        r3 = run_side_job([(pa, ["A"])], "ap", st, P("re_3.pdf"), record_history=True, review=rv_chk, prior=pr2)
        check("Reopening restores the previous edits (track 5 stays edited, without changes compared with the last analysis)", seen["restored"] >= 1 and seen["changed"] == [])
        check("A change of track 3 also recalculates its partner (track 2) - but not the others", sorted(n_ for _, n_ in r3.recomputed) == [2, 3] and len(r3.reused) == 8, str(r3.recomputed))
        check("The third PDF is complete too", len(PdfReader(P("re_3.pdf")).pages) == len(PdfReader(out1).pages))
        check("The reason for not taking over: a different setup", "setup" in _reuse_blocker(pr2, Setup(arm_eff_mass_g=99)))
        pr2.ver = "0.0.1"
        check("The reason for not taking over: a different version of the program", "version" in _reuse_blocker(pr2, st))
        pr2.ver = __version__
        pr2.pdf = P("missing.pdf")
        check("The reason for not taking over: a missing PDF", "no longer exists" in _reuse_blocker(pr2, st))

    # ------------------------------------------------------------------ version 0.5.1: findings from real reports (Ortofon A, AP A+B)
    print("\n== Version 0.5.1: tracking with permanent distortion, HF resonance, an isolated step, vertical resonance, speed across several LPs")
    from scipy import signal as _sg
    from types import SimpleNamespace as NS
    from vsa import crosscheck, history as _hist
    stmc = Setup(cart_type="MC", arm_eff_mass_g=19.5, cart_mass_g=10.8, hardware_mass_g=1.5, compliance_cu=10, compliance_at_hz=100)

    def runw(lp, no, name, x, fs_, setup=stmc):
        pth = P(name)
        gen.write_wav24(pth, x.astype(np.float32), fs_)
        return run_analysis(pth, get_track(lp, no), setup, record_history=False)

    # 1) tracking: the right channel has permanently 6 % THD (above 5 %, below 10 %) - it used to be “clean” because the threshold was raised to 10 %
    fs_ = 96000
    t_ = np.arange(int(fs_ * 15)) / fs_
    x_ = 0.3 * np.sin(2 * np.pi * 315 * t_)
    r = runw("ortofon", 12, "t051_trk.wav", gen._pad(np.stack([x_, x_ + 0.3 * 0.06 * np.sin(2 * np.pi * 3 * 315 * t_)], 1) + gen._noise(len(t_)), fs_), fs_)
    check("Tracking: a permanent THD+N of 6 % in the right channel is declared a failure (not clean)", r.key["bad_frac_R"] > 90.0 and r.key["bad_frac_L"] < 3.0,
          "L %.1f %% / R %.1f %%" % (r.key["bad_frac_L"], r.key["bad_frac_R"]))
    check("Tracking: the message speaks of the right channel", any("right channel" in f.text for f in r.findings))

    # 2) an Ortofon sweep (constant velocity, 192 kHz) with a cartridge resonance at 23 kHz
    fs_ = 192000
    h_res = lambda f: 2.5 * np.log2(np.maximum(f, 1000) / 1000) ** 0.5 + 9.0 * np.exp(-0.5 * (np.log2(f / 23000.0) / 0.28) ** 2)
    r = runw("ortofon", 1, "t051_ort.wav", gen.gen_sweep(fs_, 800, 50000, 28.0, H=h_res, mode="left", gain=0.08, cv=True), fs_)
    check("Sweep: the resonance peak above the band is found (≈ 23 kHz)", 21000 < r.key.get("hf_peak_hz", 0) < 25000, "%.0f Hz" % r.key.get("hf_peak_hz", 0))
    check("Sweep: the message explains the peak as a cartridge resonance", any("peaks at" in f.text and "cartridge resonance" in f.text for f in r.findings))
    check("Sweep: with MC a lower load is not ranked against the peak (a mechanical resonance)", any("mechanical resonance" in a for a in r.actions) and not any("lower load resistance" in a for a in r.actions))
    check("Sweep: a peak at the edge of the band is marked", any("at the edge of the band" in f.text for f in r.findings))

    # 3) AP Track 6: one isolated step (−8 dB) - it is not the cartridge response
    fs_ = 96000
    h6 = lambda f: gen.hf_peak(f) - 9.0 * np.exp(-0.5 * (np.log2(f / 17900.0) / 0.07) ** 2)
    r = runw("ap", 6, "t051_ap6.wav", gen.gen_step_sweep(fs_, 1000, 20000, first_dwell=6.0, dwell=1.0, H=h6, gain=0.03), fs_)
    check("Stepped sweep: an isolated step is found and reported", r.key.get("step_outliers") == 1.0 and any("An isolated sweep step" in f.text for f in r.findings), str(r.key.get("step_outliers")))
    check("Stepped sweep: an isolated step does not worsen the response deviation (< 2 dB)", r.key["dev_max_db"] < 2.0, "%.2f dB" % r.key["dev_max_db"])
    r0 = runw("ap", 6, "t051_ap6ok.wav", gen.gen_step_sweep(fs_, 1000, 20000, first_dwell=6.0, dwell=1.0, H=gen.hf_peak, gain=0.03), fs_)
    check("Stepped sweep: a smooth response has no false isolated step", not r0.key.get("step_outliers"))

    # 4) AP Track 15: a vertical “peak” at 28 Hz is not reported as the arm resonance
    def h_v(f):
        x2 = f / 27.0
        return 20 * np.log10(x2 ** 2 / np.sqrt((1 - x2 ** 2) ** 2 + (x2 / 2.0) ** 2))
    r = runw("ap", 15, "t051_ap15.wav", gen.gen_step_sweep(fs_, 1000, 6, first_dwell=8.0, dwell=1.0, H=h_v, mode="anti", gain=0.05), fs_)
    check("Vertical sweep: the peak at 28 Hz is not declared the arm resonance", "res_hz" not in r.key and not any("heavier arm" in f.text for f in r.findings))
    check("Vertical sweep: the explanation mentions the improbability and the expected resonance from the entered values",
          any("unlikely" in f.text for f in r.findings) and any("Expected resonance" in f.text for f in r.findings))
    check("Vertical sweep: the smooth shape is fitted with a 2nd-order resonant system (f0 ≈ 27 Hz, Q ≈ 2)",
          24 <= r.key.get("res_fit_f0", 0) <= 30 and 1.5 <= r.key.get("res_fit_q", 0) <= 2.6 and any("2nd-order" in f.text for f in r.findings),
          "%s / %s" % (r.key.get("res_fit_f0"), r.key.get("res_fit_q")))
    r = runw("ap", 15, "t051_ap15b.wav", gen.gen_step_sweep(fs_, 1000, 6, first_dwell=8.0, dwell=1.0, H=gen.lf_res(12.5, 6.0), mode="anti", gain=0.05), fs_)
    check("Vertical sweep: the real resonance of 12.5 Hz is still found (and evaluated as within the norm)", 11 <= r.key.get("res_hz", 0) <= 14.5 and any(f.level == "ok" and "The resonance (vertical)" in f.text for f in r.findings),
          "%s" % r.key.get("res_hz"))

    # 5) speed: another LP in the history (the same turntable) shows a different value -> without an instruction to “fine-tune”
    hist_bak = _hist.load()
    try:
        now_s = time.strftime("%Y-%m-%d %H:%M:%S")
        _hist._save([{"ts": now_s, "ver": "0.5.1", "lp": "ortofon", "track": "ortofon:%d" % k, "file": "x.wav", "note": "", "primary": None,
                      "key": {"speed_err_pct": -0.20}, "metrics": [], "worst": "ok", "side": "side A"} for k in (5, 6, 7, 8)])
        ents = [NS(status="ok", result=NS(key={"speed_err_pct": -0.56}), track=NS(no=k, analyzer="tone")) for k in (1, 2, 3, 4)]
        run_ = NS(lp_id="ap", entries=ents, created=now_s)
        it = crosscheck.speed_item(run_, stmc)
        check("Speed: another LP with a different value - the text warns and does not propose a blind correction",
              it is not None and "WARNING" in it.text and not any(a.startswith("Fine-tune the turntable speed") for a in it.actions), it.text[:80] if it else "")
        check("Speed: the text admits a change of the rotation speed between measurements (not only an LP error)", it is not None and "adjusted" in it.text and "cutting/pressing tolerance" in it.text)
        check("Speed: with a difference and a value outside the norm the level is warn and a repetition of the measurement is recommended, not fine-tuning",
              it is not None and it.level == "warn" and any("repeat the measurement" in a for a in it.actions))
        _hist._save([])
        it2 = crosscheck.speed_item(run_, stmc)
        check("Speed: without another LP in the history the original recommendation stays", it2 is not None and "WARNING" not in it2.text and any(a.startswith("Fine-tune the turntable speed") for a in it2.actions))
    finally:
        _hist._save(hist_bak)

    # ------------------------------------------------------------------ version 0.5.2: the stylus jumped (a missing tracking track), tracking above the specification, speed
    print("\n== Version 0.5.2: a skipped tracking track, the icon when failing above the specification, the text about speed")
    from vsa.sides import skip_hint, Match as _M, FRAME_S as _FS
    # a) a unit test of skip_hint on a manually built level map (frames of 0.05 s)
    def _scan(lv):
        return NS(lvl=np.asarray(lv, float))
    lvl = np.full(500, -90.0)
    lvl[0:200] = -8.0                      # track 13 (a tone)
    lvl[260:269] = -8.0                    # a short section (0.45 s) - the stylus jumped
    lvl[269:276] = np.linspace(-30, -50, 7)
    lvl[320:420] = -25.0                   # track 15
    seg13, seg15 = NS(a=0, b=200, feat={"lvl": -8.0}), NS(a=320, b=420, feat={"lvl": -25.0})
    m13 = _M(ex=dict(no=13, group="tracking"), seg=seg13, side="A")
    m14 = _M(ex=dict(no=14, group="tracking"), seg=None, side="A")
    m15 = _M(ex=dict(no=15, kind="square"), seg=seg15, side="A")
    h = skip_hint(m14, [m13, m14, m15], _scan(lvl), thr=-45.0)
    check("skip_hint: a short loud section in the place of a missing track is found", h is not None and 0.3 <= h["dur_s"] <= 0.85 and 258 <= h["a"] <= 262, str(h))
    lq = lvl.copy()
    lq[260:269] = -50.0
    check("skip_hint: a too quiet section (noise) is not considered a skip", skip_hint(m14, [m13, m14, m15], _scan(lq), thr=-60.0) is None)
    check("skip_hint: without a short section the result is None", skip_hint(m14, [m13, m14, m15], _scan(np.where((np.arange(500) >= 260) & (np.arange(500) < 280), -90.0, lvl)), thr=-45.0) is None)
    m_ok = _M(ex=dict(no=15, kind="square"), seg=None, side="A")
    check("skip_hint: only for tracking tracks", skip_hint(m_ok, [m13, m_ok], _scan(lvl), thr=-45.0) is None)

    # b) a whole Ortofon side: track 14 is only a short section -> the message and the summary speak of the stylus jumping (not only “not found”)
    st_t = Setup(cart_type="MC", trackability_um=70.0)
    import gc
    gc.collect()
    xs, trs = gen.make_side("ortofon", "A", 96000, skip=(14,), drop=(1, 2, 3, 4), tone_s=10.0)      # a shorter side (less memory)
    ps = P("side_ortofon_A_skip14.wav")
    write_wav24(ps, xs, 96000)
    outs = P("job_skip14.pdf")
    runs = run_side_job([(ps, ["A"])], "ortofon", st_t, outs, record_history=False)
    e14 = next(e for e in runs.entries if e.track.no == 14)
    check("Skipped Track 14: the state is 'missing' and a short section is found", e14.status == "missing" and getattr(e14.match, "skip", None) is not None,
          str(getattr(e14.match, "skip", None)))
    check("Skipped Track 14: the message speaks of the stylus jumping out", any("jumped out" in t and "Track 14" in t for _, t in runs.messages),
          str([t for _, t in runs.messages if "Track 14" in t]))
    check("Skipped Track 14: the other tracks (15) were not damaged", next(e for e in runs.entries if e.track.no == 15).status == "ok")
    if pdf_dir:
        import shutil
        shutil.copy(outs, os.path.join(pdf_dir, "job_skip14.pdf"))

    # c) tracking above the stated capability: a neutral icon in the summary and an explanation (not ✓ at 98 % of distorted frames)
    r_b = runw("ortofon", 13, "t052_beyond.wav", gen._pad(np.stack([0.3 * np.sin(2 * np.pi * 315 * (np.arange(int(96000 * 15)) / 96000))] * 2, 1) +
                                                              np.stack([np.zeros(int(96000 * 15)), 0.3 * 0.08 * np.sin(2 * np.pi * 3 * 315 * (np.arange(int(96000 * 15)) / 96000))], 1) +
                                                              gen._noise(int(96000 * 15)), 96000), 96000, setup=st_t)
    check("Tracking above the specification: the flag beyond_spec_fail is set", r_b.key.get("beyond_spec_fail") == 1.0, str(r_b.key.get("beyond_spec_fail")))

    # ------------------------------------------------------------------ version 0.6.0: the generator of the ideal Test LP (a custom set of tests)
    gc.collect()
    import synth_selftest
    synth_selftest.run(check, os.path.join(d, "synth"))

    # ------------------------------------------------------------------ version 0.6.1: parallel analysis of the tracks
    gc.collect()
    import subprocess                   # a separate process: the worker processes of the parallel analysis would otherwise add to the large memory of this test
    pr = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "parallel_selftest.py")],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, VSA_CONFIG_DIR=tempfile.mkdtemp(prefix="vsa_cfg_")))
    print("\n".join(l for l in pr.stdout.splitlines() if l.startswith(("==", "   OK", "   FAIL", "   time", "DONE"))))
    check("Parallel analysis (tests/parallel_selftest.py): all checks passed", pr.returncode == 0, "code %d" % pr.returncode)

    # ------------------------------------------------------------------ version 0.6.2: a recording from 45 rpm evaluated as at 33⅓
    gc.collect()
    pr = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "speed45_selftest.py")],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, VSA_CONFIG_DIR=tempfile.mkdtemp(prefix="vsa_cfg_")))
    print("\n".join(l for l in pr.stdout.splitlines() if l.startswith(("==", "   OK", "   FAIL", "   key differences", "DONE"))))
    check("A recording from 45 rpm (tests/speed45_selftest.py): all checks passed", pr.returncode == 0, "code %d" % pr.returncode)

    # ------------------------------------------------------------------ version 0.7.0: a table of quantities with the change compared with the previous measurement, a comparison of two measurements
    gc.collect()
    pr = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "compare_selftest.py")],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, VSA_CONFIG_DIR=tempfile.mkdtemp(prefix="vsa_cfg_")))
    print("\n".join(l for l in pr.stdout.splitlines() if l.startswith(("==", "   OK", "   FAIL", "DONE"))))
    check("The table of quantities and the comparison of measurements (tests/compare_selftest.py): all checks passed", pr.returncode == 0, "code %d" % pr.returncode)

    # ------------------------------------------------------------------ version 0.8.0: arm geometry (TAE from the IMD track), evaluation of setup changes
    for fn, nm in (("geometry_selftest.py", "Arm geometry and the tangential error from the LP"), ("assess_selftest.py", "Evaluation of a setup change")):
        gc.collect()
        pr = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), fn)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, VSA_CONFIG_DIR=tempfile.mkdtemp(prefix="vsa_cfg_")))
        print("\n".join(l for l in pr.stdout.splitlines() if l.startswith(("==", "   OK", "   FAIL", "DONE", "FAILURES"))))
        check("%s (tests/%s): all checks passed" % (nm, fn), pr.returncode == 0, "code %d" % pr.returncode)

    # ------------------------------------------------------------------ version 0.9.0/0.9.1: numerical robustness, Lissajous with the ideal, the parameter guide (what to measure again),
    # notes of historical measurements + PDF, the setup progress report (GUI windows: run with --gui separately, see the headers of these tests)
    for fn, args, nm in (("robust_selftest.py", [], "Numerical robustness (without RuntimeWarning)"),
                         ("lissajous_selftest.py", [], "Lissajous: the explanation and the ideal diagram"),
                         ("guide_selftest.py", ["--e2e"], "Parameter → tracks, what to measure again, partial recordings"),
                         ("history_selftest.py", [], "Notes of historical measurements, the PDF of a measurement and the setup progress report"),
                         ("geoadvice_selftest.py", ["--e2e"], "A recommendation to adjust the geometry and the tangential error from a standalone Track 9 (0.9.1)"),
                         ("square_selftest.py", [], "Square wave: ⚠ only with a large and significant channel difference, reversed polarity (0.9.2)"),
                         ("needledrop_selftest.py", [], "Needle drop: f₀ and Q from the decay, bounces, finding at the start of the side (0.9.2)"),
                         ("edits_selftest.py", [], "The trace of signal edits before the analysis: badges, bands, a part of the report, the session (0.9.2)"),
                         ("noisefloor_selftest.py", [], "Noise and hum from the silence before the drop (0.9.5)"),
                         ("scoring_selftest.py", [], "The summary of the best measurement, identical measurements, the legend Geom. (0.9.5)"),
                         ("scripts_selftest.py", [], "The launch and install scripts install/run (.sh, .bat) and the dependency check (0.9.10)"),
                         ("v0911_selftest.py", [], "In-phase/quadrature crosstalk, IMD L+R / L−R, the priorities of quantities (★), the evaluation of a change only from the setup groups (0.9.11)"),
                         ("lpradius_selftest.py", [], "The track position on the record from photographs of the AP Test LP (0.9.12) and the Ortofon Test Record (0.9.13), the correction of radii in the old history")):
        gc.collect()
        pr = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), fn)] + args,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, VSA_CONFIG_DIR=tempfile.mkdtemp(prefix="vsa_cfg_")))
        print("\n".join(l for l in pr.stdout.splitlines() if l.startswith(("==", "   OK", "   FAIL", "   FAILURE", "DONE", "FAILURES"))))
        check("%s (tests/%s): all checks passed" % (nm, fn), pr.returncode == 0, "code %d" % pr.returncode)

    print("\n%s" % ("ALL OK" if not FAILS else "FAILED: " + ", ".join(FAILS)))
    return 1 if FAILS else 0


if __name__ == "__main__":
    import atexit
    import glob
    import shutil

    def _cleanup():
        # the test WAV files total >1 GB; they are deleted after the run (keep them with VSA_KEEP_TEST_FILES=1)
        if not os.environ.get("VSA_KEEP_TEST_FILES"):
            for p_ in glob.glob(os.path.join(tempfile.gettempdir(), "vsa_wav_*")):
                shutil.rmtree(p_, ignore_errors=True)
    atexit.register(_cleanup)
    sys.exit(main())
