#!/usr/bin/env python3
"""A printable two-point protractor (a template for setting the overhang and the angle of the cartridge) for a given distance pivot - spindle (d).

The template is a vector PDF in A4 format at the scale 1 : 1. For a given d and two null points r1, r2

        L = √(d² + r1·r2)        sin β = (r1 + r2) / (2 L)        overhang = L − d

(the same relations as in vsa/geometry.py). The stylus tip at a null point lies on the path (a circle with the radius L around the arm axis) and the cartridge is meant to be
parallel to the tangent of the groove. The template is valid only for the d for which it was created (±0.1 mm).

Usage (from the application folder, in its environment that has matplotlib):
    python tools/protractor.py --d 292.0                       # all four geometries into the folder templates/
    python tools/protractor.py --d 292.0 --preset lofgren_b    # one geometry
    python tools/protractor.py --d 292.0 --nulls 65 119        # custom null points
    python tools/protractor.py --d 292.0 --mirror              # the arm to the left of the platter (a mirror image)

Geometries: baerwald (66.0 / 120.9), lofgren_b (70.3 / 116.6), stevenson (60.325 / 117.4) and manufacturer (the null points of the Pro-Ject Signature 12
from the manual: d 291.6 mm, L 304.8 mm, β 18°; the template recalculates them to the given d).
"""
import argparse
import math
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

R_OUT, R_IN = 146.05, 60.325
SPINDLE_D = 7.2                                   # diameter of the Signature 12 spindle [mm]
MFR = {"d": 291.6, "L": 304.8, "beta": 18.0}      # the manufacturer's geometry (Pro-Ject Signature 12)

PRESETS = {
    "baerwald": ("Baerwald / Löfgren A (IEC)", 66.0, 120.9),
    "lofgren_b": ("Löfgren B (IEC)", 70.3, 116.6),
    "stevenson": ("Stevenson (IEC)", 60.325, 117.4),
}


def tae_deg(r, L, d, beta):
    s = r / (2 * L) + (L * L - d * d) / (2 * L * r)
    return math.degrees(math.asin(s)) - beta


def null_radii(L, d, beta):
    p = 2 * L * math.sin(math.radians(beta))
    q = L * L - d * d
    disc = p * p - 4 * q
    s = math.sqrt(disc)
    return 0.5 * (p - s), 0.5 * (p + s)


def geometry(d, r1, r2):
    """(L, β°, overhang) from d and the null points."""
    L = math.sqrt(d * d + r1 * r2)
    return L, math.degrees(math.asin((r1 + r2) / (2 * L))), L - d


def stylus_xy(r, L, d):
    """Position of the stylus tip at the radius r from the spindle: spindle at the origin, arm axis on +x, the tip on the side y < 0 (a right-hand arm)."""
    x = (r * r + d * d - L * L) / (2 * d)
    return x, -math.sqrt(r * r - x * x)


def fmt(v, n=2, sign=False):
    s = f"{v:+.{n}f}" if sign else f"{v:.{n}f}"
    return s.replace("-", "−")


def build(d, name, r1, r2, path, mirror=False, note=""):
    L, beta, over = geometry(d, r1, r2)
    P1, P2 = stylus_xy(r1, L, d), stylus_xy(r2, L, d)
    sx = -1.0 if mirror else 1.0                       # mirror: the x axis is reversed (the arm on the left)
    X0, Y0 = (140.0 if mirror else 70.0), 195.0        # position of the spindle on the page [mm]

    fig = plt.figure(figsize=(210 / 25.4, 297 / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 210)
    ax.set_ylim(0, 297)
    ax.set_aspect("equal")
    ax.axis("off")
    clip = Rectangle((7, 7), 196, 283, transform=ax.transData)

    def T(x, y):
        return X0 + sx * x, Y0 + y

    def line(p, q, lw=0.25, color="#555555", ls="-", z=2):
        a, b = T(*p), T(*q)
        h, = ax.plot([a[0], b[0]], [a[1], b[1]], color=color, lw=lw, ls=ls, solid_capstyle="butt", zorder=z)
        h.set_clip_path(clip)

    def poly(pts, lw=0.3, color="#555555", ls="-", z=2):
        xs, ys = zip(*[T(*p) for p in pts])
        h, = ax.plot(xs, ys, color=color, lw=lw, ls=ls, zorder=z)
        h.set_clip_path(clip)

    def text(x, y, s, size=7, ha="left", va="center", color="#111111", weight="normal", page=False, rot=0):
        px, py = (x, y) if page else T(x, y)
        ax.text(px, py, s, fontsize=size, ha=ha if not (mirror and not page) else {"left": "right", "right": "left"}.get(ha, ha),
                va=va, color=color, fontweight=weight, rotation=rot, zorder=5)

    # --- edges of the recording (circles around the spindle)
    for R, lab in ((R_OUT, "edge of the recording r = 146.05"), (R_IN, "end of the recording r = 60.325")):
        th = [math.radians(a) for a in range(-179, 1)]
        poly([(R * math.cos(t), R * math.sin(t)) for t in th], lw=0.35, color="#999999", ls=(0, (1.5, 2)))
    a_out, a_in = math.radians(80), math.radians(32)
    text(-R_OUT * math.cos(a_out), -R_OUT * math.sin(a_out) + 3.0, "edge of the recording r = 146.05", size=5.5, color="#777777", ha="right")
    text(-R_IN * math.cos(a_in) + 2.0, -R_IN * math.sin(a_in) - 3.0, "end of the recording r = 60.325", size=5.5, color="#777777", ha="left")

    # --- path of the stylus tip (a circle with the radius L around the arm axis)
    arc = []
    for i in range(0, 4001):
        th = math.pi + i * (0.6 / 4000)
        x, y = d + L * math.cos(th), L * math.sin(th)
        if 52.0 <= math.hypot(x, y) <= 150.0 and y < 0:
            arc.append((x, y))
    poly(arc, lw=0.45, color="#1f4f8f", ls=(0, (4, 2)), z=3)
    ax_, ay_ = arc[-1]
    text(ax_ + 3.0, ay_ + 1.0, f"stylus tip path (R = L = {fmt(L)} mm)", size=5.5, color="#1f4f8f")

    # --- the spindle - pivot axis
    line((SPINDLE_D / 2 + 1, 0), (150, 0), lw=0.3, color="#888888", ls=(0, (6, 2, 1, 2)))
    text(34, 2.8, "→ towards the arm pivot", size=5.5, color="#666666")

    # --- spindle
    cx, cy = T(0, 0)
    ax.add_patch(plt.Circle((cx, cy), SPINDLE_D / 2, fill=False, lw=0.35, ec="#000000", ls=(0, (2, 1.2)), zorder=4))
    line((-9, 0), (9, 0), lw=0.3, color="#000000", z=4)
    line((0, -9), (0, 9), lw=0.3, color="#000000", z=4)
    text(0, 11.5, f"spindle hole ⌀ {fmt(SPINDLE_D, 1)} mm - cut out", size=6, ha="center")

    # --- grids at the null points
    for (x, y), r, tag in ((P1, r1, "P1"), (P2, r2, "P2")):
        ux, uy = x / r, y / r                       # direction from the spindle to the point
        tx, ty = -uy, ux                            # tangent of the groove = the direction in which the cartridge should lie
        H = 18.0
        for k in range(-int(H // 2), int(H // 2) + 1):
            o = 2.0 * k
            major = (k % 5 == 0)
            col, lw = ("#777777", 0.25) if major else ("#aaaaaa", 0.18)
            if k == 0:
                col, lw = "#000000", 0.45
            # lines parallel to the tangent (shifted along the radial)
            line((x + ux * o - tx * H, y + uy * o - ty * H), (x + ux * o + tx * H, y + uy * o + ty * H), lw=lw, color=col, z=2)
            # perpendicular lines (shifted along the tangent)
            line((x + tx * o - ux * H, y + ty * o - uy * H), (x + tx * o + ux * H, y + ty * o + uy * H), lw=lw, color=col, z=2)
        px, py = T(x, y)
        ax.add_patch(plt.Circle((px, py), 0.9, fill=False, lw=0.5, ec="#cc0000", zorder=4))
        line((x - 1.8, y), (x + 1.8, y), lw=0.35, color="#cc0000", z=4)
        line((x, y - 1.8), (x, y + 1.8), lw=0.35, color="#cc0000", z=4)
        lx = x - H - 8.0
        text(lx, y + 6.5, f"{tag}   r = {fmt(r, 2 if r != int(r) else 1)} mm", size=7.5, weight="bold", color="#cc0000", ha="right")
        text(lx, y + 2.0, "grid lines = direction of the cartridge", size=5.5, color="#666666", ha="right")
        text(lx, y - 1.8, "(sides of the body parallel)", size=5.5, color="#666666", ha="right")

    # --- header and parameters
    text(10, 281, "Protractor - two-point setup of the arm", size=13, weight="bold", page=True)
    text(10, 274, f"{name}", size=10, weight="bold", color="#1f4f8f", page=True)
    rows = [
        f"distance arm pivot - spindle centre  d = {fmt(d)} mm   (the template is valid only for this d, ±0.1 mm)",
        f"null points  {fmt(r1, 2)} / {fmt(r2, 2)} mm      effective length  L = {fmt(L)} mm      overhang  L − d = {fmt(over)} mm",
        f"cartridge angle (offset)  β = {fmt(beta)}°    (manufacturer: {fmt(MFR['beta'], 2)}°)",
        "tangential error with the correct setup  δ(r):  " + "   ".join(f"{int(r)}: {fmt(tae_deg(r, L, d, beta), 2, True)}°" for r in (60, 80, 100, 120, 146)),
    ]
    if note:
        rows.append(note)
    for i, s in enumerate(rows):
        text(10, 266 - i * 5.0, s, size=7, page=True)
    text(10, 266 - len(rows) * 5.0 - 6.5, "For an arm with the pivot at the right rear of the platter (like the Pro-Ject Signature 12). For an arm on the left create the template with the option “--mirror”.", size=6.5, page=True)
    text(10, 266 - len(rows) * 5.0 - 1.0, "PRINT: 100 % (without “fit to page”). After printing check the 100 mm lines (horizontal at the bottom, vertical on the right) with a caliper.",
         size=6.5, weight="bold", color="#cc0000", page=True)

    # --- procedure
    steps = [
        "PROCEDURE",
        "1. Cut out the spindle hole and put the template on the platter (without a record),",
        "    the spindle in the hole. The arm and the cartridge are set to d according to the header.",
        "2. Lower the stylus tip with the lift onto the cross P1 (never drag the stylus over the paper).",
        "    Turn the template until the tip lies on the cross P1 and the printed arc",
        "    follows the path of the stylus tip when the arm is swung to P2.",
        "3. Lift, move the arm to P2, lower it. The tip must hit the cross P2.",
        "    If it does not, shift the cartridge in the slots forward/backward (this sets",
        "    the overhang) and repeat 2-3 until both points fit.",
        "4. At both P1 and P2 turn the cartridge (angle β) so that the sides of its body are",
        "    parallel to the grid lines. Turning moves the tip slightly,",
        "    so repeat 2-4 until everything fits at once.",
        "5. Tighten the screws (without moving the cartridge), check P1 and P2.",
        "6. Set the azimuth and VTA only after that (geometry → tracking force → anti-skating →",
        "    VTA → azimuth), then measure Track 9 (IMD) and Tracks 2+3.",
    ]
    ix = 10.0 if mirror else 108.0
    for i, s in enumerate(steps):
        text(ix, 176 - i * 4.6, s, size=6.2, weight="bold" if i == 0 else "normal", page=True)

    # --- 100 mm scales (horizontal at the bottom, vertical on the right)
    bx, by = 55.0, 20.0
    ax.plot([bx, bx + 100], [by, by], color="#000000", lw=0.5, zorder=4)
    for k in range(0, 101, 10):
        h = 3.0 if k % 50 == 0 else 1.6
        ax.plot([bx + k, bx + k], [by, by + h], color="#000000", lw=0.4, zorder=4)
    for k in (0, 50, 100):
        text(bx + k, by - 3.0, f"{k}", size=6, ha="center", page=True)
    text(bx + 50, by + 6.0, "100 mm (check of the print scale)", size=6, ha="center", page=True)
    vx, vy = 196.0, 60.0
    ax.plot([vx, vx], [vy, vy + 100], color="#000000", lw=0.5, zorder=4)
    for k in range(0, 101, 10):
        h = 3.0 if k % 50 == 0 else 1.6
        ax.plot([vx - h, vx], [vy + k, vy + k], color="#000000", lw=0.4, zorder=4)
    text(vx - 3.5, vy + 50, "100 mm", size=6, ha="center", page=True, rot=90)

    text(10, 11, f"Vinyl Setup Analyzer · tools/protractor.py · d = {fmt(d)} mm · {name} · print 1 : 1, A4", size=5.5, color="#777777", page=True)
    fig.savefig(path, format="pdf", metadata={"Title": f"Protractor d = {fmt(d)} mm - {name}", "Creator": "Vinyl Setup Analyzer tools/protractor.py"})
    plt.close(fig)
    return {"L": L, "beta": beta, "overhang": over, "P1": P1, "P2": P2}


def main(argv=None):
    ap = argparse.ArgumentParser(description="A printable two-point protractor (PDF, A4, 1:1) for a given d.")
    ap.add_argument("--d", type=float, required=True, help="distance arm pivot - spindle centre [mm]")
    ap.add_argument("--preset", default="all", help="baerwald | lofgren_b | stevenson | manufacturer | all (default)")
    ap.add_argument("--nulls", type=float, nargs=2, metavar=("R1", "R2"), help="custom null points [mm] (instead of --preset)")
    ap.add_argument("--out", default="templates", help="output folder (default: templates)")
    ap.add_argument("--mirror", action="store_true", help="the arm to the left of the platter (a mirror image)")
    a = ap.parse_args(argv)

    jobs = []
    if a.nulls:
        jobs.append(("custom", f"Custom null points {fmt(a.nulls[0], 1)} / {fmt(a.nulls[1], 1)} mm", a.nulls[0], a.nulls[1], ""))
    else:
        mn = null_radii(MFR["L"], MFR["d"], MFR["beta"])
        ids = ["baerwald", "lofgren_b", "stevenson", "manufacturer"] if a.preset == "all" else [a.preset]
        for i in ids:
            if i == "manufacturer":
                jobs.append((i, "Manufacturer (Pro-Ject Signature 12)", mn[0], mn[1],
                             f"null points from the manual (d {fmt(MFR['d'], 1)} / L {fmt(MFR['L'], 1)} / β {fmt(MFR['beta'], 0)}°) recalculated to d = {fmt(a.d)} mm"))
            elif i in PRESETS:
                jobs.append((i, PRESETS[i][0], PRESETS[i][1], PRESETS[i][2], ""))
            else:
                ap.error("unknown geometry: " + i)
    os.makedirs(a.out, exist_ok=True)
    for pid, name, r1, r2, note in jobs:
        path = os.path.join(a.out, f"protractor_d{a.d:.1f}_{pid}.pdf")
        g = build(a.d, name, r1, r2, path, mirror=a.mirror, note=note)
        print(f"{path}: L {g['L']:.2f} mm, overhang {g['overhang']:.2f} mm, β {g['beta']:.2f}°")
    return 0


if __name__ == "__main__":
    sys.exit(main())
