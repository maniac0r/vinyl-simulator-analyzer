"""Needle drop (track no. 0, since 0.9.2): measuring the arm resonance from the decay, bounces, searching for the drop in a recording of a whole side.

Usage:  python tests/needledrop_selftest.py         (takes ~1-2 min; writes into a temporary directory)
It is called from run_selftest.py as a separate process.
"""
import os
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))
os.environ.setdefault("VSA_WORKERS", "1")

import numpy as np                      # noqa: E402
import make_test_wavs as gen            # noqa: E402
from vsa import catalog, history, session, synth    # noqa: E402
from vsa.analyzers import needledrop    # noqa: E402
from vsa.analyzers.common import AnalysisError      # noqa: E402
from vsa.core import run_analysis, analyze_audio    # noqa: E402
from vsa.model import Audio, Setup      # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail))
    if not cond:
        FAILS.append(name)


def noise(n, fs, level=1.5e-4, seed=3):
    return np.random.default_rng(seed).normal(0.0, level, (n, 2))


def with_drop(fs, dur=8.0, t_hit=2.0, seed=3, **kw):
    n = int(dur * fs)
    x = noise(n, fs, seed=seed)
    x += synth.drop_signal(fs, 0, n, t_hit, **kw)
    return x


def has(res, lv, key):
    return any(f.level == lv and key in f.text for f in res.findings)


def main():
    tmp = tempfile.mkdtemp(prefix="vsa_nd_")
    fs = 96000
    print("\n== Needle drop: measuring from the decay (a synthetic model: a damped sinusoid + a ringing impact)")

    x = with_drop(fs, f0=9.0, zeta=0.11, balance_db=2.0)
    m = needledrop.measure(x, fs)
    fm = m["fit_M"]
    check("f₀ = 9.0 Hz (±0.15)", fm is not None and abs(fm["f"] - 9.0) < 0.15, "%.3f" % (fm["f"] if fm else float("nan")))
    check("Q = 4.55 (±15 %)", fm is not None and abs(fm["Q"] / (1 / 0.22) - 1.0) < 0.15, "%.2f" % (fm["Q"] if fm else float("nan")))
    check("the impact time ≈ 2.000 s (±1 ms)", abs(m["t_hp"] - 2.0) < 0.001, "%.4f" % m["t_hp"])
    check("the difference of the peaks L − R ≈ +2 dB (±1)", abs(m["peak_diff_db"] - 2.0) < 1.0, "%.2f" % m["peak_diff_db"])
    check("a clean impact: no bounce", len(m["bounces"]) == 0, str(m["bounces"]))
    check("the decay is predominantly lateral (L−R at least 10 dB below L+R)", m.get("sv_db", 0) < -10.0, "%.1f" % m.get("sv_db", 0))
    check("−20 dB in ≈ 0.37 s (ln10/(ζω))", abs(m["decay20_s"] - np.log(10) / (0.11 * 2 * np.pi * 9.0)) < 0.05, "%.3f" % m["decay20_s"])

    x = with_drop(fs, f0=12.0, zeta=0.30, balance_db=-1.0)
    fm = needledrop.measure(x, fs)["fit_M"]
    check("a more strongly damped system: f₀ = 12 Hz, Q = 1.67", fm is not None and abs(fm["f"] - 12.0) < 0.5 and abs(fm["Q"] - 1.67) < 0.35,
          "%s" % ("%.2f Hz Q %.2f" % (fm["f"], fm["Q"]) if fm else None))

    x = with_drop(fs, f0=9.0, zeta=0.11, bounce_ms=45.0)
    m = needledrop.measure(x, fs)
    check("a bounce after 45 ms is found (−12 dB)", len(m["bounces"]) >= 1 and abs(m["bounces"][0]["dt_ms"] - 45.0) < 3.0 and -16.0 < m["bounces"][0]["rel_db"] < -8.0,
          str([(round(b["dt_ms"], 1), round(b["rel_db"], 1)) for b in m["bounces"]]))

    try:
        needledrop.measure(noise(int(6 * fs), fs), fs)
        check("a recording without an impact: AnalysisError", False)
    except AnalysisError:
        check("a recording without an impact: AnalysisError", True)

    print("\n== Needle drop: a separate track 0 (analyser, report, history)")
    tr = catalog.get_track("ortofon", 0)
    check("get_track(lp, 0) = Needle drop for both LPs", tr.analyzer == "needledrop" and catalog.get_track("ap", 0).analyzer == "needledrop" and tr.title.startswith("Needle drop"))
    check("the list of LP tracks stays 1…N without the drop, the list for the interface has it in addition at the beginning",
          all(t.no > 0 for t in catalog.get_lp("ap").tracks) and catalog.tracks_with_drop(catalog.get_lp("ap"))[0].no == 0
          and [t.no for t in catalog.tracks_with_drop(catalog.get_lp("ap"), "B")][:2] == [0, 11])
    p = os.path.join(tmp, "drop.wav")
    gen.write_wav24(p, with_drop(fs, f0=9.0, zeta=0.11, balance_db=2.0).astype(np.float32), fs)
    st = Setup(arm_eff_mass_g=12, cart_mass_g=6, hardware_mass_g=1, compliance_cu=25, cart_type="MM", vtf_rec_g=1.8)
    res = run_analysis(p, tr, st, record_history=False)
    check("the keys nd_f0_hz and nd_q", abs(res.key["nd_f0_hz"] - 9.0) < 0.15 and 3.9 < res.key["nd_q"] < 5.3, "%.2f / %.2f" % (res.key["nd_f0_hz"], res.key["nd_q"]))
    check("finding: the resonance in the recommended band", has(res, "ok", "recommended band"))
    check("finding: Q > 4 = weak damping (warn) and an action", has(res, "warn", "weakly damped") and any("damping" in a.lower() for a in res.actions))
    check("finding: a clean impact (ok)", has(res, "ok", "settled cleanly"))
    check("the primary value is Q", res.primary and res.primary[0] == "nd_q")
    check("the note ‘what the needle drop does not tell’ (VTF, VTA, azimuth, anti-skating)", any("tracking force (VTF)" in t and "azimut" in t for _lv, t in res.notes))
    check("4 needle drop graphs", len(res.plots) == 4, str([pl.title for pl in res.plots]))
    from vsa.report import build_report
    figs = build_report(res, st)
    check("the report is rendered", len(figs) >= 2, "%d pages" % len(figs))

    # 45 rpm: the arm resonance does not depend on the speed - the values must not be “stretched”
    x = with_drop(fs, f0=9.0, zeta=0.11)
    a45 = Audio(x=x.astype(np.float32), fs=fs / 1.35, bits=24, path=p, fmt="PCM", stretch=1.35)
    r45 = analyze_audio(a45, tr, st, record_history=False)
    check("45 rpm (stretch 1.35): f₀ still 9.0 Hz", abs(r45.key["nd_f0_hz"] - 9.0) < 0.2, "%.2f" % r45.key["nd_f0_hz"])

    # history: the second measurement is compared with the first (Q)
    os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_nd_")
    run_analysis(p, tr, st, record_history=True)
    p2 = os.path.join(tmp, "drop2.wav")
    gen.write_wav24(p2, with_drop(fs, f0=9.0, zeta=0.30, balance_db=0.0, seed=5).astype(np.float32), fs)
    r2 = run_analysis(p2, tr, st, record_history=True)
    check("history: the comparison of Q (before → now)", any("Damping" in r for r in r2.history_cmp), str(r2.history_cmp[:2]))
    check("history: the record has the key ortofon:0", any(r.get("track") == "ortofon:0" for r in history.load()))

    print("\n== Needle drop: searching in a recording of a whole side")
    n = int(10 * fs)
    start = int(8.0 * fs)
    x = noise(n, fs)
    x += synth.drop_signal(fs, 0, n, 2.0, f0=9.0, zeta=0.11, balance_db=2.0)
    read = lambda a, b: x[a:b]          # noqa: E731
    d, why = needledrop.find_side_drop(read, fs, 0, start)
    check("finds the drop before the first track", d is not None and abs(d["i_main"] / fs - 2.0) < 0.003, "%s %s" % (d and round(d["i_main"] / fs, 3), why))
    check("the cut-out: from the start of the file (the impact is 2 s from it), at most 6 s after the impact, ends before the track",
          d is not None and d["i0"] == 0 and d["i1"] <= int(start - 0.1 * fs) and d["i1"] - d["i_main"] <= 6.0 * fs + 1)
    check("the confidence is in 0-1 and the distance from the noise is large", d is not None and 0.3 <= d["conf"] <= 1.0 and d["ratio_db"] > 40.0,
          str(d and (round(d["conf"], 2), round(d["ratio_db"], 1))))
    xc = noise(n, fs)
    xc += synth.drop_signal(fs, 0, n, 2.0, a_lat=0.0, a_vert=0.0)            # only a sharp pulse (a crackle of the record), without the arm decay
    d2, why2 = needledrop.find_side_drop(lambda a, b: xc[a:b], fs, 0, start)
    check("a crackle alone without the arm decay is not considered a drop", d2 is None and "crackle" in why2, why2)
    xq = noise(n, fs)
    d3, why3 = needledrop.find_side_drop(lambda a, b: xq[a:b], fs, 0, start)
    check("a silent groove without an impact: not found", d3 is None and "there is no distinct impact" in why3, why3)
    # the end of the music (a sudden jump from a tone to digital silence) just before the searched section: it is not a drop (an ideal synthetic LP: the end of side A)
    xm = noise(n, fs, level=2e-8)
    tt = np.arange(n) / fs
    xm[:int(1.0 * fs)] += (0.126 * np.sin(2 * np.pi * 1000.0 * tt[:int(1.0 * fs)]))[:, None]
    d5, why5 = needledrop.find_side_drop(lambda a, b: xm[a:b], fs, int(0.5 * fs), start)
    check("the end of a tone (a jump to silence) in the searched section is not considered a drop", d5 is None, "%s | %s" % (d5 and round(d5["i_main"] / fs, 3), why5))
    d6, why6 = needledrop.find_side_drop(lambda a, b: xm[a:b], fs, int(0.99 * fs), start)
    check("... not even when the section starts exactly at the end of the music (the edge of the section)", d6 is None, "%s | %s" % (d6 and round(d6["i_main"] / fs, 3), why6))
    d4, why4 = needledrop.find_side_drop(read, fs, 0, int(2.5 * fs))
    check("an impact just before the start of a track (< 0.6 s after the impact): not found, with a reason", d4 is None and "close" in why4, why4)

    print("\n== Needle drop: a file of a whole side (AP side B, 48 kHz) - track 0 is first, before track 11")
    from vsa.sidejob import run_side_job, NothingChanged, DetectionError
    fs2 = 48000
    xs, truth = gen.make_side("ap", "B", fs2)
    xs = xs.astype(np.float64)
    nlead = int(4.0 * fs2)
    xs[:nlead] += synth.drop_signal(fs2, 0, nlead, 0.8, f0=9.5, zeta=0.15, balance_db=-2.5)
    pf = os.path.join(tmp, "side_b.wav")
    gen.write_wav24(pf, np.clip(xs, -1, 1).astype(np.float32), fs2)
    out = os.path.join(tmp, "side_b.pdf")
    run = run_side_job([(pf, ["B"])], "ap", st, out, record_history=True)
    nos = [(e.side, e.track.no) for e in run.entries]
    check("records: (B,0) is first and tracks 11-16 follow", nos[:2] == [("B", 0), ("B", 11)] and len(nos) == 7, str(nos))
    e0 = run.entries[0]
    core11 = run.entries[1].match.seg.a * run.maps[0][1].frame          # the start of the signal of track 11 (the cut of the track starts ≈ 1.5 s earlier)
    check("needle drop: result OK, f₀ ≈ 9.5 Hz, the cut ends before the signal of track 11",
          e0.status == "ok" and e0.result is not None and abs(e0.result.key["nd_f0_hz"] - 9.5) < 0.3 and e0.match.i1 <= core11,
          "%s" % (e0.result.key.get("nd_f0_hz") if e0.result else e0.error))
    check("the other tracks were not disturbed (tracks 11-16 found)", all(e.status == "ok" for e in run.entries[1:]), str([(e.track.no, e.status) for e in run.entries]))
    check("the history contains ap:0", any(r.get("track") == "ap:0" for r in history.load()))
    from pypdf import PdfReader
    check("the PDF has the drop pages right after the summary", e0.page_count >= 3 and e0.page_start >= 1 and e0.page_start + e0.page_count <= len(PdfReader(out).pages),
          "%d+%d" % (e0.page_start, e0.page_count))
    ss = [s for s in session.list_sessions("ap") if s["pdf"] == out]
    check("the session was saved", len(ss) == 1)
    pr = session.load_prior(ss[0])
    check("session: the result of the drop is saved (B,0)", ("B", 0) in pr.jobs[0].entries and pr.jobs[0].entries[("B", 0)]["status"] == "ok")
    try:
        run_side_job([(pf, ["B"])], "ap", st, os.path.join(tmp, "same.pdf"), record_history=True, prior=pr)
        check("reopening without a change: NothingChanged (the drop is not recalculated)", False)
    except NothingChanged:
        check("reopening without a change: NothingChanged (the drop is not recalculated)", True)

    # a partial recording: “0” alone is not possible (a separate track)
    try:
        run_side_job([(pf, ["B"])], "ap", st, os.path.join(tmp, "only0.pdf"), record_history=False, only={0})
        check("a partial recording with track 0 only: an understandable error", False)
    except DetectionError as ex:
        check("a partial recording with track 0 only: an understandable error", "separate track" in str(ex), str(ex)[:80])

    print("\n== Needle drop: a recording without a drop (only the LF “striker” from the generator) - nothing is reported as a drop")
    xs2, _ = gen.make_side("ap", "B", fs2)
    pf2 = os.path.join(tmp, "side_b_nodrop.wav")
    gen.write_wav24(pf2, xs2, fs2)
    run2 = run_side_job([(pf2, ["B"])], "ap", st, os.path.join(tmp, "nodrop.pdf"), record_history=False)
    check("without a drop: no record no. 0, only information", all(e.track.no != 0 for e in run2.entries) and any("I did not find the stylus drop in the recording" in t for _lv, t in run2.messages),
          str([t[:60] for _lv, t in run2.messages if "needle drop" in t]))

    print("\n%s" % ("ALL OK" if not FAILS else "FAILURES: %s" % FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
