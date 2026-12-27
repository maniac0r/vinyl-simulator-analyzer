"""Numerical robustness: no RuntimeWarning (division 0/0) with quiet/zero sections (since 0.9.0; reported from the terminal: sides.py:53 and :102).

Standalone:  python tests/robust_selftest.py
"""
import os
import sys
import tempfile
import warnings

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))

import numpy as np          # noqa: E402


class _Src:
    def __init__(self, x, fs):
        self.x, self.fs, self.stretch = x, fs, 1.0

    def read(self, a, b):
        return self.x[a:b]


def run(check, tmp=None):
    from vsa import sides
    print("\n== Version 0.9.0: numerical robustness (RuntimeWarning)")
    fs = 48000
    N = sides._scan_frame_len(fs)
    nfr = 6
    rng = np.random.default_rng(1)
    t = np.arange(nfr * N) / fs
    cases = {
        "complete silence (zeros)": np.zeros((nfr * N, 2)),
        "silence + 1 tone in one channel": np.stack([0.1 * np.sin(2 * np.pi * 1000 * t), np.zeros_like(t)], 1),
        "noise, micro-level (1e-9)": 1e-9 * rng.standard_normal((nfr * N, 2)),
        "ordinary noise": 0.01 * rng.standard_normal((nfr * N, 2)),
    }
    for name, x in cases.items():
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            out = sides.scan_block(_Src(x, fs), 0, nfr, N)
        bad = [str(i.message) for i in w if issubclass(i.category, RuntimeWarning)]
        finite = all(np.all(np.isfinite(v)) for v in out.values())
        check("scan_block - %s: without a RuntimeWarning and everything finite" % name, not bad and finite, "; ".join(bad) + ("" if finite else " (NaN/inf in the output)"))


if __name__ == "__main__":
    fails = []

    def check(name, ok, info=""):
        print("   %s   %s %s" % ("OK " if ok else "FAILURE", name, "" if ok else info))
        if not ok:
            fails.append(name)
    run(check)
    print("\nDONE: %s" % ("ALL OK" if not fails else "FAILURES: %d" % len(fails)))
    sys.exit(1 if fails else 0)
