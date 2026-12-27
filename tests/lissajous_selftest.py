"""Lissajous in the report (since 0.9.0): an explanation + the same diagram from ideal data next to the measured one.

Standalone:  python tests/lissajous_selftest.py
"""
import os
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))
os.environ.setdefault("VSA_WORKERS", "1")

import numpy as np          # noqa: E402
import soundfile as sf      # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond:
        FAIL.append(name)


def tone_checks():
    from vsa.analyzers import tone
    print("== ideal Lissajous: the tilt of the main axis according to the track mode")
    want = {"mono": 45.0, "antiphase": 135.0, "left": 0.0, "right": 90.0}
    for mode, th in want.items():
        s = np.stack(tone._lis_ideal(mode), 1)
        st = tone._lis_stats(s)
        d = abs((st["tilt"] - th + 90.0) % 180.0 - 90.0)
        check("ideal %-9s: tilt %.0f°, axis ratio ≈ 0" % (mode, th), d < 0.5 and st["ratio"] < 1e-6, "tilt %.2f°, ratio %.3g" % (st["tilt"], st["ratio"]))
    check("the table of ideal tilts corresponds", tone._LIS_IDEAL_TILT == want)
    # a measured pattern with an error: R 6 dB quieter → the tilt departs from 45° and the explanation states it
    s = np.stack(tone._lis_ideal("mono"), 1)
    s[:, 1] *= 0.5
    st = tone._lis_stats(s)
    check("R 6 dB quieter: tilt ≈ 26.6° and bal ≈ −6 dB", abs(st["tilt"] - 26.565) < 0.1 and abs(st["bal"] + 6.02) < 0.05, str(st))
    s2 = np.stack(tone._lis_ideal("mono"), 1)
    s2[:, 1] = np.roll(s2[:, 0], 12)                                   # phase shift → an ellipse
    check("phase shift of R: the axes widen (axis ratio > 0)", tone._lis_stats(s2)["ratio"] > 0.1)
    txt = tone._lis_explain("mono", st)
    check("the explanation: what it is, the ideal, how to read the deviations, the measured value", all(w in txt for w in ("oscilloscope", "ideal cartridge", "How to read", "26.6", "45")), txt[:120])
    for mode in want:
        t2 = tone._lis_explain(mode, tone._lis_stats(np.stack(tone._lis_ideal(mode), 1)))
        check("the explanation for %s is non-empty and states the ideal" % mode, len(t2) > 300 and "ideal" in t2)


def report_checks():
    from vsa import core, report
    from vsa.model import Setup
    from vsa.catalog import get_track
    print("== report: the measured and the ideal diagram side by side (tracks 1, 2, 3)")
    fs = 48000
    t = np.arange(fs * 20) / fs
    rng = np.random.default_rng(3)
    d = tempfile.mkdtemp(prefix="vsa_lis_")
    cases = {1: ("mono", 45.0, lambda: (0.2 * np.sin(2 * np.pi * 1000 * t), 0.2 * 0.933 * np.sin(2 * np.pi * 1000 * t - np.radians(8)))),
             2: ("left", 0.0, lambda: (0.2 * np.sin(2 * np.pi * 1000 * t), 0.2 * 0.03 * np.sin(2 * np.pi * 1000 * t))),
             3: ("right", 90.0, lambda: (0.2 * 0.03 * np.sin(2 * np.pi * 1000 * t), 0.2 * np.sin(2 * np.pi * 1000 * t)))}
    for no, (mode, tilt, gen) in cases.items():
        L, R = gen()
        L = L + 1e-4 * rng.standard_normal(len(t))
        R = R + 1e-4 * rng.standard_normal(len(t))
        p = os.path.join(d, "t%d.wav" % no)
        sf.write(p, np.stack([L, R], 1), fs, subtype="PCM_24")
        res = core.run_analysis(p, get_track("ap", no), Setup(), record_history=False)
        sp = [s for s in res.plots if s.ideal is not None]
        check("Track %d: the Lissajous graph has an ideal version and an explanation" % no, len(sp) == 1 and len(sp[0].explain) > 400 and "IDEAL" in sp[0].ideal_title and "MEASURED" in sp[0].title)
        if not sp:
            continue
        figs = report.build_pages_plots(res)
        axs = [ax for f in figs for ax in f.axes if ax.get_title("left").startswith(("Lissajous", "Lissajous z"))]
        check("Track %d: the report has two Lissajous graphs side by side (the same height, the left one is measured)" % no, len(axs) == 2
              and abs(axs[0].get_position().y0 - axs[1].get_position().y0) < 1e-6 and axs[0].get_position().x0 < axs[1].get_position().x0
              and "MEASURED" in axs[0].get_title("left") and "IDEAL" in axs[1].get_title("left"))
        if len(axs) == 2:
            check("Track %d: both axes have the same range and the same scales (directly comparable)" % no, axs[0].get_xlim() == axs[1].get_xlim() and axs[0].get_ylim() == axs[1].get_ylim()
                  and axs[0].get_aspect() == axs[1].get_aspect())
            ln = max(axs[1].lines, key=lambda l: len(l.get_xdata()))        # the data line (the axes 0 are short)
            from vsa.analyzers import tone
            ok = len(ln.get_xdata()) > 100 and abs((tone._lis_stats(np.stack([ln.get_xdata(), ln.get_ydata()], 1))["tilt"] - tilt + 90.0) % 180.0 - 90.0) < 0.5
            check("Track %d: the ideal diagram has a tilt of %.0f° (%s)" % (no, tilt, mode), ok)
            ml = max(axs[0].lines, key=lambda l: len(l.get_xdata()))
            m = np.stack([ml.get_xdata(), ml.get_ydata()], 1)
            check("Track %d: the measured diagram is normalised (|x|,|y| ≤ 1) and is not empty" % no, len(m) > 100 and np.max(np.abs(m)) <= 1.0 + 1e-9 and np.max(np.abs(m)) > 0.5)
        txt = "\n".join(t_.get_text() for f in figs for ax in f.axes for t_ in ax.texts)
        txt = " ".join(txt.split())                                      # line wrapping must not decide
        check("Track %d: the explanation is in the report" % no, "oscilloscope" in txt and "How to read" in txt)
        if no == 1:
            for i, f in enumerate(figs):
                f.savefig(os.path.join(d, "pg%d.png" % i), dpi=60)
            print("   preview:", d)


if __name__ == "__main__":
    tone_checks()
    report_checks()
    print("\nDONE: %s" % ("ALL OK" if not FAIL else "FAILURES: %d - %s" % (len(FAIL), "; ".join(FAIL))))
    sys.exit(1 if FAIL else 0)
