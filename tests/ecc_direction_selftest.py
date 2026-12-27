"""Eccentricity: the direction of the LP rotation - an independent physical simulation (the platter turns clockwise when viewed from above).

The real geometry is simulated: the centre of the groove in the laboratory frame = (platter offset + LP offset) rotated with the platter; the LP is on the platter
rotated by δ counter-clockwise or clockwise; the onset of the tone is the point of the LP that passes under the stylus. From the speed deviation a fit
gives the phasor as in eccrot.ecc_vector and it is decomposed with eccrot.decompose.   Usage: python tests/ecc_direction_selftest.py"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("VSA_LANG", "en")
from vsa import eccrot

fails = []


def check(name, ok, info=""):
    print("   %s %s %s" % ("OK  " if ok else "FAIL", name, info))
    if not ok:
        fails.append(name)


E_G = 0.15 * np.exp(1j * 0.7)       # offset of the platter axis/spindle (in platter coordinates, angles counter-clockwise)
E_L = 0.20 * np.exp(1j * 2.1)       # offset of the groove centre relative to the LP hole (in LP coordinates)
PSI_ON = 0.5                         # angle of the track start in LP coordinates
W = 2 * np.pi * (100.0 / 3.0) / 60.0
F_ROT = W / (2 * np.pi)


def measure(delta_ccw_deg, spin_cw=True):
    """The phasor z(measurement) for an LP rotated on the platter by `delta_ccw_deg` counter-clockwise (negative = clockwise)."""
    d = np.radians(delta_ccw_deg)
    s = -1.0 if spin_cw else 1.0                       # the angle of a platter point in the laboratory frame changes as s·W·t (counter-clockwise positive)
    t_on = -(PSI_ON + d) / (s * W)                     # the LP point PSI_ON (lab angle PSI_ON + d + s·W·t) is under the stylus (lab angle 0)
    t_on += 2 * np.pi / W * np.ceil(-t_on * W / (2 * np.pi))     # the first such instant after t = 0
    t = np.linspace(0.0, 60.0, 6001)
    c = np.exp(1j * s * W * (t + t_on)) * (E_G + np.exp(1j * d) * E_L)      # groove centre in the lab frame
    dev = np.real(c * np.exp(-1j * 0.3))                                     # projection onto a fixed direction (a constant phase)
    A = np.column_stack([np.cos(W * t), np.sin(W * t)])
    a, b = np.linalg.lstsq(A, dev, rcond=None)[0]
    return complex(a, -b)


print("== Eccentricity - the direction of the LP rotation (physical simulation, platter clockwise)")
for rot_name, delta, ccw in (("counter-clockwise", +90.0, True), ("clockwise", -90.0, False), ("counter-clockwise by 135°", +135.0, True),
                             ("clockwise by 60°", -60.0, False)):
    z = [measure(0.0), measure(delta)]
    ang = abs(delta)
    r = eccrot.decompose(z, [0, ang], ccw=ccw)
    r_bad = eccrot.decompose(z, [0, ang], ccw=not ccw)
    check("LP rotated %s: the correct direction entered ⇒ |LP| = 0.20 and |turntable| = 0.15" % rot_name,
          abs(abs(r["z_lp"]) - 0.20) < 1e-3 and abs(abs(r["z_dev"]) - 0.15) < 1e-3, "%.4f %.4f" % (abs(r["z_lp"]), abs(r["z_dev"])))
    check("LP rotated %s: the opposite direction differs from the correct one (the test is sensitive)" % rot_name, abs(abs(r_bad["z_lp"]) - 0.20) > 5e-3, "%.4f" % abs(r_bad["z_lp"]))
# 180°: the direction does not matter
z = [measure(0.0), measure(180.0)]
a1, a2 = eccrot.decompose(z, [0, 180], ccw=True), eccrot.decompose(z, [0, 180], ccw=False)
check("Rotation by 180°: the direction does not matter", abs(abs(a1["z_lp"]) - abs(a2["z_lp"])) < 1e-6 and abs(abs(a1["z_lp"]) - 0.20) < 1e-3)
# three measurements (0°, 90° against the direction, 180° against the direction)
z3 = [measure(0.0), measure(90.0), measure(180.0)]
r3 = eccrot.decompose(z3, [0, 90, 180], ccw=True)
check("Three measurements (0°, 90°, 180° counter-clockwise): the remainder of the model ≈ 0", float(np.max(np.abs(r3["resid"]))) < 1e-6 and abs(abs(r3["z_lp"]) - 0.20) < 1e-3)
# check of the texts: the platter does not turn counter-clockwise
import re
for fn in ("vsa/eccrot.py", "vsa/gui.py", "vsa/__main__.py"):
    txt = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", fn), encoding="utf8").read()
    check("%s: no claim that the platter turns counter-clockwise" % fn, not re.search("counter-?clockwise[^\\n]{0,12}(like|just like) the platter turns", txt))
print("\nDONE: %s" % ("ALL OK" if not fails else "FAILURES: %d - %s" % (len(fails), "; ".join(fails))))
sys.exit(1 if fails else 0)
