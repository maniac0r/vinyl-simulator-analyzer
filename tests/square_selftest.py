"""The square wave (Ortofon 15) since 0.9.2: ⚠ “The channels differ” only with a large and statistically significant difference; a smaller difference is only information.

Usage:  python tests/square_selftest.py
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
from vsa.catalog import get_track      # noqa: E402
from vsa.core import run_analysis      # noqa: E402
from vsa.model import Setup            # noqa: E402
from vsa.analyzers import square       # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail))
    if not cond:
        FAILS.append(name)


def run(tmp, name, x, fs=192000):
    p = os.path.join(tmp, name)
    gen.write_wav24(p, x.astype(np.float32), fs)
    return run_analysis(p, get_track("ortofon", 15), Setup(), record_history=False)


def levels(res):
    return [(f.level, f.text[:90]) for f in res.findings if "The channels differ" in f.text or "A small difference" in f.text or "almost identical" in f.text]


def has(res, lv, key):
    return any(f.level == lv and key in f.text for f in res.findings)


def main():
    tmp = tempfile.mkdtemp(prefix="vsa_sq_")
    print("\n== Square wave: warning thresholds (0.9.2)")
    kw = dict(fs=192000, dur=6, duty=0.7, Q=4.0)

    r0 = run(tmp, "sq0.wav", gen.gen_square(delayR_us=0.0, **kw))
    check("shift 0 µs: OK, no ⚠ and no ‘A small difference’", has(r0, "ok", "almost identical") and not has(r0, "warn", "The channels differ") and not has(r0, "info", "A small difference"),
          str(levels(r0)))

    r6 = run(tmp, "sq6.wav", gen.gen_square(delayR_us=6.0, **kw))
    check("shift 6 µs: only the information ‘A small difference’ (without ⚠)", has(r6, "info", "A small difference") and not has(r6, "warn", "The channels differ"), str(levels(r6)))
    check("shift 6 µs: measured ≈ 6 µs", abs(r6.key["sq_delay_us"] - 6.0) < 1.5, "%.1f" % r6.key["sq_delay_us"])

    r14 = run(tmp, "sq14.wav", gen.gen_square(delayR_us=14.0, **kw))
    check("shift 14 µs: ⚠ ‘The channels differ’ with the shift", has(r14, "warn", "The channels differ") and has(r14, "warn", "time offset"), str(levels(r14)))

    # the shape: R has a different ringing than L
    xl = gen.gen_square(delayR_us=0.0, **kw)
    xr = gen.gen_square(delayR_us=0.0, f_ring=4000.0, Q=0.8, fs=192000, dur=6, duty=0.7)
    xs = xl.copy()
    xs[:, 1] = xr[:, 1]
    rs = run(tmp, "sq_shape.wav", xs)
    check("a markedly different shape of R (correlation < 0.97): ⚠ with a text about the shape", rs.key["sq_corr"] < square.CORR_WARN and has(rs, "warn", "the shape differs"),
          "corr %.3f %s" % (rs.key["sq_corr"], levels(rs)))

    # a slight shape difference: 0.97 ≤ correlation < 0.99 -> info
    found = None
    for fr, q in ((17000.0, 3.0), (17000.0, 2.6), (16000.0, 4.0), (15500.0, 4.0), (15000.0, 4.0), (14000.0, 4.0), (13000.0, 4.0)):
        xr = gen.gen_square(delayR_us=0.0, f_ring=fr, Q=q, fs=192000, dur=6, duty=0.7)
        xm = xl.copy()
        xm[:, 1] = xr[:, 1]
        rm = run(tmp, "sq_mid.wav", xm)
        if square.CORR_WARN <= rm.key["sq_corr"] < square.CORR_OK:
            found = rm
            break
    if found is None:
        print("   (a variant with a correlation of 0.97-0.99 was not found, the check skipped; the last %.3f)" % rm.key["sq_corr"])
    else:
        check("a slight shape difference (0.97 ≤ correlation < 0.99): only information", has(found, "info", "A small difference") and not has(found, "warn", "The channels differ"),
              "corr %.3f %s" % (found.key["sq_corr"], levels(found)))

    # the opposite polarity stays “bad”
    xi = xl.copy()
    xi[:, 1] = -xi[:, 1]
    ri = run(tmp, "sq_inv.wav", xi)
    check("the opposite polarity of R: still ‘bad’", any(f.level == "bad" and "opposite polarity" in f.text for f in ri.findings), str(levels(ri)))

    # the note about azimuth/geometry is in every report and does not say that azimuth changes nothing
    n0 = [t for lv, t in r0.notes if "not used to assess azimuth" in t]
    check("the note ‘neither azimuth nor geometry’ is in the report", len(n0) == 1, str(len(n0)))
    check("the note states the effect of azimuth on the amplitude ratio (≈ 0.3 dB per 1°)", n0 and "0.3 dB per 1°" in n0[0])
    check("the ⚠ text no longer states azimuth as a possible cause of the difference", not any("cartridge asymmetry, azimuth" in f.text for f in r14.findings))

    # a check of the number 0.3 dB / 1°: the L/R ratio for a lateral signal and an azimuth error θ is tan(45° + θ)
    check("tan(45°+1°) ≈ 0.30 dB", abs(20 * np.log10(np.tan(np.radians(46.0))) - 0.30) < 0.02)

    print("\n%s" % ("ALL OK" if not FAILS else "FAILURES: %s" % FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
