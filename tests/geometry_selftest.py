"""Test of the electronic verification of the arm geometry (0.8.0): the geometry formulas (an independent coordinate calculation), the estimate of the tangential error from the IMD track
(a simulation with speed variation, noise, hum and an AM component), deciding on the sign, and - with the --e2e switch - the whole analysis of side A of a synthetic
Test LP with an inserted tangential error, including a differential measurement after rotating the cartridge.

The fast part: seconds. The E2E part: ~3-4 min (generates and analyses two synthetic LPs).   python tests/geometry_selftest.py [--e2e]"""
import math
import os
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_")

import numpy as np                       # noqa: E402
from scipy import signal                 # noqa: E402
from vsa import align, geometry as G, riaa  # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond:
        FAIL.append(name)


def near(a, b, tol):
    return abs(a - b) <= tol


# ====================================================================== 1) geometry
print("== geometry: null points, standard setups, directions")
d, b, o = G.preset_geometry(230.0, "baerwald")
check("Baerwald 9\": overhang ≈ 18.1 mm, β ≈ 24.0°", near(o, 18.05, 0.1) and near(b, 23.97, 0.05), "%.2f / %.2f" % (o, b))
n1, n2 = G.null_radii(230.0, d, b)
check("null points 66.0 and 120.9 mm", near(n1, 66.0, 0.01) and near(n2, 120.9, 0.01), "%.2f / %.2f" % (n1, n2))
check("δ = 0 at the null points", near(float(G.tae_deg(66.0, 230.0, d, b)), 0.0, 1e-6) and near(float(G.tae_deg(120.9, 230.0, d, b)), 0.0, 1e-6))
d2, b2, o2 = G.preset_geometry(304.8, "baerwald")
check("Signature 12 (L = 304.8): overhang ≈ 13.4 mm (manufacturer 13.2 mm)", near(o2, 13.4, 0.1), "%.2f" % o2)
check("Löfgren B and Stevenson differ from Baerwald", G.preset_geometry(304.8, "lofgren_b")[2] != o2 and G.preset_geometry(304.8, "stevenson")[2] != o2)


def coord_delta(L, dd, beta, r):
    """An independent calculation by coordinates (spindle at (0,0), the arm pivot at (d,0), the tip below the axis; the platter turns clockwise)."""
    sx = (r * r - L * L + dd * dd) / (2 * dd)
    sy = -math.sqrt(r * r - sx * sx)
    S, P = np.array([sx, sy]), np.array([dd, 0.0])
    u = (P - S) / np.linalg.norm(P - S)
    th = math.atan2(sy, sx)
    t = np.array([math.sin(th), -math.cos(th)])
    a = -math.radians(beta)
    axis = np.array([math.cos(a) * u[0] - math.sin(a) * u[1], math.sin(a) * u[0] + math.cos(a) * u[1]])
    ang = math.degrees(math.atan2(axis[1], axis[0]) - math.atan2(t[1], t[0]))
    while ang > 90:
        ang -= 180
    while ang <= -90:
        ang += 180
    return ang


check("the formula δ(r) agrees with the independent coordinate calculation (5 radii)",
      all(near(float(G.tae_deg(r, 304.8, d2, b2)), coord_delta(304.8, d2, b2, r), 0.005) for r in (62, 75, 95, 120, 145)))
check("rotating the cartridge clockwise by +1° decreases δ by 1° at all radii",
      all(near(coord_delta(304.8, d2, b2 + 1.0, r) - coord_delta(304.8, d2, b2, r), -1.0, 0.005) for r in (62, 95, 145)))
check("shifting the base away from the spindle by +1 mm: δ decreases (the sign agrees with ∂δ/∂d < 0), sensitivity 0.5-0.6°/mm at 95 mm",
      G.dtae_dd(95.0, 304.8, d2, b2) < 0 and 0.4 < abs(G.dtae_dd(95.0, 304.8, d2, b2)) < 0.7, "%.3f" % G.dtae_dd(95.0, 304.8, d2, b2))

def shift_coord(L, dd, beta, r, shift):
    sx = (r * r - L * L + dd * dd) / (2 * dd)
    sy = -math.sqrt(r * r - sx * sx)
    S, P = np.array([sx, sy]), np.array([dd, 0.0])
    u = (P - S) / np.linalg.norm(P - S)
    c, s = math.cos(math.radians(-beta)), math.sin(math.radians(-beta))
    a = np.array([c * u[0] - s * u[1], s * u[0] + c * u[1]])
    S2 = S - shift * a
    L2 = np.linalg.norm(S2 - P)
    u2 = (P - S2) / L2
    return float(L2), -math.degrees(math.atan2(u2[0] * a[1] - u2[1] * a[0], u2[0] * a[0] + u2[1] * a[1]))


ok = True
for sh in (-2.0, -0.5, 1.0, 2.5):
    L2, bb = shift_coord(230.0, d, b, 100.0, sh)
    L3, _, b3 = G.shift_cartridge(230.0, d, b, sh)
    ok &= near(L2, L3, 1e-6) and near(bb, b3, 1e-6)
check("shifting the cartridge in the headshell (changes L and β) agrees with the coordinate calculation", ok)
for diff in (0.6, -0.4):
    o = G.correction_options(304.8, d2, b2, 95.0, diff)
    p0 = float(G.tae_deg(95.0, 304.8, d2, b2))
    a1 = float(G.tae_deg(95.0, 304.8, d2, b2 + o["rotate_deg"]))
    a2 = float(G.tae_deg(95.0, 304.8, d2 + o["slide_mm"], b2))
    La, da, ba = G.apply_changes(304.8, d2, b2, 0.0, o["shift_mm"], 0.0)
    a3 = float(G.tae_deg(95.0, La, da, ba))
    check("an intervention (rotation / base shift / cartridge shift) by the deviation %+.1f° decreases δ by exactly that deviation" % diff,
          near(a1, p0 - diff, 0.002) and near(a2, p0 - diff, 0.02) and near(a3, p0 - diff, 0.05), "%.3f %.3f %.3f vs %.3f" % (a1, a2, a3, p0 - diff))
fit = G.fit_two_nulls_from_delta(304.8, [(70, float(G.tae_deg(70, 304.8, d2 + 0.8, b2 - 0.3)), 0.02), (140, float(G.tae_deg(140, 304.8, d2 + 0.8, b2 - 0.3)), 0.02)],
                                 d2, b2, sig_d=3.0, sig_b=1.0)
check("a regularised fit from two radii finds (d, β)", fit is not None and near(fit[0], d2 + 0.8, 0.1) and near(fit[1], b2 - 0.3, 0.03), str(fit[:2] if fit else None))
try:
    G.reference_geometry(304.8, "custom", 0.0, 0.0)
    rej = False
except ValueError:
    rej = True
check("a custom setup with incomplete values is rejected", rej)
cg = G.reference_geometry(304.8, "custom", 291.0, 18.0)
check("a custom setup is used as entered", cg[0] == 291.0 and cg[1] == 18.0 and near(cg[2], 13.8, 1e-9))

# ====================================================================== 2) estimate from the IMD track (simulation)
print("== estimate of the tangential error from the IMD track (60 Hz + 4 kHz) - a simulation")
FS = 32000.0
A1 = 10 ** (-21 / 20) * math.sqrt(2)
U_REF = 0.07


def chain(u):
    n = len(u)
    nfft = 1 << int(np.ceil(np.log2(n + 8192)))
    f = np.fft.rfftfreq(nfft, 1 / FS)
    return np.fft.irfft(np.fft.rfft(u, nfft) * riaa._h(f) / abs(riaa._h(1000.0)), nfft)[:n] * (A1 / U_REF)


def sim_t9(delta_deg, r_mm, dur=12.0, am_pct=1.0, noise_dbfs=-100.0, seed=1, pol=1.0, flutter=True):
    rng = np.random.default_rng(seed)
    n = int(dur * FS)
    t = np.arange(n) / FS
    e = np.zeros(n)
    if flutter:
        e += 0.0004 * np.sin(2 * np.pi * 0.8 * t + 1.0) + 0.0002 * np.sin(2 * np.pi * 7.3 * t)
        w = signal.sosfilt(signal.butter(2, [3 / (FS / 2), 40 / (FS / 2)], btype="band", output="sos"), rng.standard_normal(n))
        e += 0.00015 * w / np.std(w)
    tw = t + np.cumsum(e) / FS
    f1, f2 = 60.0, 4000.0
    u60 = U_REF * 0.8 / float(riaa.playback_gain(f1))
    u4 = U_REF * 0.2 / float(riaa.playback_gain(f2))
    w1, w2 = 2 * math.pi * f1, 2 * math.pi * f2
    v = 2 * math.pi * r_mm * 1e-3 * 33.333 / 60.0
    tau = pol * (-(u60 / w1) * np.cos(w1 * tw)) * math.tan(math.radians(delta_deg)) / v
    tt = tw - tau
    am = 1 + am_pct / 100 * math.sqrt(2) * np.cos(w1 * tw + 0.7)
    u = u60 * np.sin(w1 * tt) + u4 * am * np.sin(w2 * tt)
    s = 2 * chain(u) + rng.standard_normal(n) * 10 ** (noise_dbfs / 20) * 2
    s += 2 * 10 ** (-65 / 20) * np.sin(2 * math.pi * 50 * t) + 2 * 10 ** (-70 / 20) * np.sin(2 * math.pi * 100 * t + 0.3)
    return s


class _R:
    def __init__(self):
        self.key, self.notes, self.metrics, self.extras = {}, [], [], []

    def add(self, *a):
        self.metrics.append(a)


def estimate(s, r_mm, b_ref=2 * A1):
    from vsa.analyzers import imd
    res = _R()
    imd._am_pm(res, s, FS, 60.0, 4000.0)
    k = res.key
    t = align.pm_tae(k["pm_k"], k["pm_kq"], k["pm_sig"], k["b60_sum"], k["f1_hz"], k["f2_hz"], r_mm, 33.333, b_ref)
    return k, t


for delta, r in ((0.0, 100), (1.0, 100), (-1.0, 100), (2.0, 100), (-2.0, 60), (1.5, 140), (0.3, 100), (-0.5, 80)):
    k, t = estimate(sim_t9(delta, r), r)
    check("δ = %+.2f° at %d mm is found with an error < 0.02° (+ 2 %% of the value)" % (delta, r), near(t["delta_deg"], delta, 0.02 + 0.02 * abs(delta)),
          "estimate %+.3f ± %.3f°, phase outside %.1f°" % (t["delta_deg"], t["sig_deg"], t["off_deg"]))
k, t = estimate(sim_t9(1.0, 100.0, noise_dbfs=-80.0, seed=5), 100.0)
check("with noise −80 dBFS and speed variation: error < 0.05°", near(t["delta_deg"], 1.0, 0.05), "%+.3f ± %.3f" % (t["delta_deg"], t["sig_deg"]))
k, t = estimate(sim_t9(1.0, 100.0, am_pct=6.0, seed=6), 100.0)
check("a strong AM component (6 % - bad VTA) does not affect the PM estimate", near(t["delta_deg"], 1.0, 0.03) and near(k["imd_am_pct"], 6.0, 0.4), "δ %+.3f, AM %.2f %%" % (t["delta_deg"], k["imd_am_pct"]))
k0, _ = estimate(sim_t9(0.0, 100.0, am_pct=3.0), 100.0)
check("without TAE the PM ≈ 0, AM = the entered value (the AM/PM decomposition)", k0["imd_pm_pct"] < 0.03 and near(k0["imd_am_pct"], 3.0, 0.2), "AM %.3f PM %.3f" % (k0["imd_am_pct"], k0["imd_pm_pct"]))
k1, t1 = estimate(sim_t9(1.5, 100.0, am_pct=1.0), 100.0)
u60 = U_REF * 0.8 / float(riaa.playback_gain(60.0))
phi_pk = 2 * math.pi * 4000.0 * (u60 / (2 * math.pi * 60.0)) * math.tan(math.radians(1.5)) / (2 * math.pi * 0.1 * 33.333 / 60.0)
check("PM in % corresponds to the theory φ = ω_c·a60·tan δ / v (RMS = φ/√2)", near(k1["imd_pm_pct"], 100 * phi_pk / math.sqrt(2), 0.03), "%.3f vs %.3f" % (k1["imd_pm_pct"], 100 * phi_pk / math.sqrt(2)))
check("the PM phase agrees with the expected one for TAE (deflection, not velocity): deviation < 5°", t1["off_deg"] < 5.0, "%.1f°" % t1["off_deg"])
kp, tp = estimate(sim_t9(1.0, 100.0, pol=-1.0), 100.0)
check("the opposite polarity of the chain reverses the sign of the estimate (the same magnitude)", near(tp["delta_deg"], -1.0, 0.03))
ka, ta = estimate(sim_t9(1.0, 100.0), 95.0)
check("a radius error of 5 % shows up only as 5 % in the angle", near(ta["delta_deg"], 0.95, 0.03), "%.3f" % ta["delta_deg"])
kg, tg = estimate(sim_t9(1.0, 100.0), 100.0, b_ref=2 * A1 * 10 ** (1.0 / 20))
check("a level calibration of +1 dB shows up ≈ 12 % in the angle (hence a systematic uncertainty ~10 %)", 1.08 < tg["delta_deg"] / 1.0 < 1.16, "%.3f" % tg["delta_deg"])

print("== deciding on the sign and the differential measurement")
sc = align.sign_candidates(1.0, 0.05, -0.97)
check("measurement |δ| = 1.0° with the expected −0.97° → sign −, clear", sc["sign"] == -1 and sc["clear"])
sc = align.sign_candidates(0.2, 0.05, -0.8)
check("|δ| = 0.2° with the expected −0.8° → sign −, but not clear; the direction of the intervention is the same", sc["sign"] == -1 and not sc["clear"] and sc["diff"] * sc["alt_diff"] > 0)
dr = align.diff_resolve(-0.5, -0.2, -1.1, -0.8, 0.01, 0.01)
check("differential measurement: the change −0.3° corresponds to the assumption → polarity +, clear", dr and dr["pol"] == 1 and dr["clear"] and near(dr["ratio"], 1.0, 0.05) and near(dr["diff"], 0.6, 0.02), str(dr))
dr = align.diff_resolve(0.5, 0.2, -1.1, -0.8, 0.01, 0.01)
check("differential measurement with inverted polarity → pol −, δ_cur = −0.5°", dr and dr["pol"] == -1 and near(dr["delta_cur"], -0.5, 1e-6))
check("a too small geometry change (0.1°) → without evaluation", align.diff_resolve(-0.5, -0.45, -0.9, -0.8, 0.01, 0.01) is None)

# ====================================================================== 3) the whole analysis of a synthetic LP
if "--e2e" in sys.argv:
    import time
    from vsa import synth, crosscheck, history
    from vsa.model import Setup
    from vsa.sidejob import run_side_job
    print("== the whole analysis of side A of a synthetic LP with a tangential error (E2E)")
    tmp = tempfile.mkdtemp(prefix="vsa_geo_")
    L = 304.8
    d0, b0, _ = G.preset_geometry(L, "baerwald")

    def one(beta_true, setup, tag):
        p = os.path.join(tmp, "ap_%s.flac" % tag)
        synth.synth_lp("ap", p, fs=48000, bits=24, tae=dict(L=L, d=d0, beta=beta_true, pol=1.0))
        run = run_side_job([(p, ["A"])], "ap", setup, os.path.join(tmp, "r_%s.pdf" % tag), progress=lambda m: None)
        it = next((i for i in crosscheck.cross_items(run, setup) if i.topic == "geometry"), None)
        return run, it

    t0 = time.time()
    s1 = Setup(arm_eff_length_mm=L, rpm=33.333)
    run1, it1 = one(b0 - 0.6, s1, "1")
    check("1st measurement: the item Arm geometry exists and has an angle estimate", it1 is not None and "hat" in it1.data, "" if it1 else "missing")
    pred1 = float(G.tae_deg(it1.data["r_mm"], L, d0, b0))
    true1 = float(G.tae_deg(it1.data["r_mm"], L, d0, b0 - 0.6))
    check("the estimate |δ| agrees with the inserted error (±0.05°)", near(it1.data["dabs"], abs(true1), 0.05), "estimate %.3f, inserted %.3f" % (it1.data["dabs"], true1))
    check("deviation from the setup ≈ +0.6° (direction: rotate clockwise)", near(it1.data["diff"], 0.6, 0.1) and it1.data["diff"] > 0, "%.3f" % it1.data["diff"])
    check("the item is a warning and contains a concrete intervention", it1.level == "warn" and any("Tonearm geometry" in a for a in it1.actions))
    pm = [r for r in history.load() if r["track"] == "ap:9"]
    check("the history contains the radius and the estimate for T9 + a geometry snapshot", pm and "tae_hat_deg" in pm[-1]["key"] and "r_mm" in pm[-1]["key"] and pm[-1].get("geom", {}).get("L") == L)
    t9 = next((e for e in run1.entries if e.track.key == "ap:9" and e.result is not None), None)
    check("the T9 result carries the tangential error (the “Now” column in the summary must not have a dash)", t9 is not None and "tae_abs_deg" in t9.result.key and "tae_dev_deg" in t9.result.key,
          "" if t9 is None else str(sorted(k for k in t9.result.key if k.startswith("tae"))))
    from vsa import cmptable
    blk = cmptable.blocks_for_entries(run1.entries, history.load())
    rows = [r for b in blk for r in b["rows"] if r["key"] == "tae_abs_deg"]
    check("the summary table contains |δ| with the value “now”", bool(rows) and rows[0]["cur"] is not None, str(rows[:1]))
    # step: rotating the cartridge by +0.3° clockwise (β_real = β0 − 0.6 + 0.3), entered in the setup
    s2 = Setup(arm_eff_length_mm=L, rpm=33.333, geom_rot_deg=0.3)
    run2, it2 = one(b0 - 0.3, s2, "2")
    check("2nd measurement: the differential verification is evaluated and the sign is clear", it2 is not None and it2.data.get("dres") is not None and it2.data["dres"]["clear"],
          str(it2.data.get("dres")) if it2 else "")
    if it2 is not None and it2.data.get("dres"):
        dd = it2.data["dres"]
        check("the measured change of δ = the assumed one (ratio 0.9-1.1)", 0.9 <= dd["ratio"] <= 1.1, "%.3f" % dd["ratio"])
        check("the deviation from the entered (already with the rotation) setup stays ≈ +0.6° - the real β is smaller by 0.6° than was entered", near(it2.data["diff"], 0.6, 0.1),
              "%.3f" % it2.data["diff"])
    check("E2E took a reasonable time", time.time() - t0 < 600, "%.0f s" % (time.time() - t0))

print("\nDONE:", "ALL OK" if not FAIL else "FAILURES: %s" % FAIL)
sys.exit(1 if FAIL else 0)
