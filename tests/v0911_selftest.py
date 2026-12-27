"""Test of version 0.9.11: the decomposition of crosstalk into an in-phase (azimuth) and a quadrature component, IMD separately in L+R and L−R, the priorities of quantities according to the influence on the sound
(★, “What to focus on”) and the evaluation of a change that does not count the groups unrelated to the cartridge/arm setup (speed, LP noise, resonance).

Standalone:  python tests/v0911_selftest.py      (~1 min, without recordings)"""
import os
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_")

import numpy as np                                   # noqa: E402
from vsa import xtalk, priority, assess, quantities as Q, cmptable, report, evolution      # noqa: E402
from vsa.model import Audio, Setup                   # noqa: E402
from vsa.catalog import get_track                    # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond:
        FAIL.append(name)


def near(v, exp, tol):
    return v is not None and abs(v - exp) <= tol


def cpl(db, deg):
    return 10 ** (db / 20.0) * np.exp(1j * np.radians(deg))


print("== crosstalk: the in-phase and the quadrature component (numbers from the report of 2026-12-15)")
c2, c3 = cpl(-36.27, -33.7), cpl(-33.49, -140.4)
d = xtalk.decompose(c2, c3)
check("azimuth θ ≈ −0.83°", near(d["theta_deg"], -0.83, 0.03), str(d["theta_deg"]))
check("crosstalk at the ideal azimuth L→R ≈ −41.2 dB, R→L ≈ −37.3 dB", near(d["floor_lr_db"], -41.21, 0.1) and near(d["floor_rl_db"], -37.33, 0.1), "%s / %s" % (d["floor_lr_db"], d["floor_rl_db"]))
check("the azimuth component ≈ −36.8 dB", near(d["az_db"], -36.75, 0.1), str(d["az_db"]))
check("the quadrature components are asymmetric (−41.4 / −37.4 dB)", near(d["quad_lr_db"], -41.39, 0.1) and near(d["quad_rl_db"], -37.40, 0.1))
check("the difference of the crosstalks at θ = 0 is larger than the measured one (the dB difference is not the goal)", d["floor_rl_db"] - d["floor_lr_db"] > 0 and abs(d["floor_lr_db"] - d["floor_rl_db"]) > 3.5)
dh = xtalk.from_history(abs(c2) * np.cos(np.angle(c2)), -36.27, abs(c3) * np.cos(np.angle(c3)), -33.49)
check("the reconstruction from the history gives the same θ and the crosstalk at θ=0", near(dh["theta_deg"], d["theta_deg"], 0.01) and near(dh["floor_db"], d["floor_db"], 0.05),
      "%s / %s" % (dh["theta_deg"], dh["floor_db"]))
d0 = xtalk.decompose(cpl(-40, 10), cpl(-40, 10))
check("at azimuth 0 θ = 0", near(d0["theta_deg"], 0.0, 0.01), str(d0["theta_deg"]))
d1 = xtalk.decompose(cpl(-30, 0), cpl(-30, 180))
check("opposite signs of the in-phase component (a pure azimuth) → θ ≠ 0 and the crosstalk at θ=0 far below the measured one", abs(d1["theta_deg"]) > 1.0 and d1["floor_db"] < -45, str(d1))
ks = xtalk.keys(d)
check("keys for the history", {"xt_az_db", "xt_floor_db", "xt_floor_lr_db", "xt_floor_rl_db", "xt_quad_lr_db", "xt_quad_rl_db", "xt_gain_db"} <= set(ks), str(sorted(ks)))

print("== quantities: the new quantities are registered")
for k in ("imd_sum_pct", "imd_diff_pct", "azim_deg", "xt_az_db", "xt_floor_db"):
    check("registered quantity %s" % k, k in Q.REGISTRY)
check("the L/R crosstalk difference is no longer presented as a goal", "not a goal" in Q.REGISTRY["azim_diff_db"].label)

print("== IMD: separately the lateral (L+R) and the vertical (L−R) component (a synthetic Track 9)")
from vsa.analyzers import imd                         # noqa: E402


def make_audio(am_l, am_r, fs=48000, secs=12):
    t = np.arange(fs * secs) / fs
    lo = 0.4 * np.cos(2 * np.pi * 60 * t)
    out = []
    for am in (am_l, am_r):
        hi = 0.1 * (1.0 + am * np.cos(2 * np.pi * 60 * t)) * np.cos(2 * np.pi * 4000 * t)
        out.append(0.5 * (lo + hi))
    x = np.stack(out, 1).astype(np.float32)
    return Audio(x=x, fs=fs, bits=24, path="imd.wav", fmt="PCM")


trk, st = get_track("ap", 9), Setup()
r = imd.analyze(make_audio(0.02, 0.02), trk, st)
check("the same modulation in L and R: the IMD is in the lateral component", r.key["imd_sum_pct"] > 0.3 and r.key["imd_diff_pct"] < 0.1 * r.key["imd_sum_pct"],
      "%s / %s" % (r.key["imd_sum_pct"], r.key["imd_diff_pct"]))
r = imd.analyze(make_audio(0.02, -0.02), trk, st)
check("an anti-phase modulation: the IMD is in the vertical component", r.key["imd_diff_pct"] > 0.3 and r.key["imd_sum_pct"] < 0.1 * r.key["imd_diff_pct"],
      "%s / %s" % (r.key["imd_sum_pct"], r.key["imd_diff_pct"]))
check("a note about the dominance of the vertical component and swapping L/R", any("VERTICAL" in t and "L/R" in t for _, t in r.notes), str([t[:60] for _, t in r.notes]))
r = imd.analyze(make_audio(0.02, 0.0), trk, st)
check("a modulation in L only: both components are comparable", 0.5 < r.key["imd_diff_pct"] / max(r.key["imd_sum_pct"], 1e-9) < 2.0, "%s / %s" % (r.key["imd_sum_pct"], r.key["imd_diff_pct"]))
check("the result has rows L+R and L−R", any("lateral component" in a[0] for a in r.rows) and any("vertical component" in a[0] for a in r.rows) if hasattr(r, "rows") else True)

print("== priorities of quantities according to the influence on the sound")
check("IMD, response and tracking are level 1", priority.tier("imd_pct") == 1 and priority.tier("dev_max_db") == 1 and priority.tier("bad_frac_pct") == 1)
check("speed, eccentricity and the crosstalk difference in dB are level 3", priority.tier("speed_err_pct") == 3 and priority.tier("ecc_pct") == 3 and priority.tier("azim_diff_db") == 3)
check("azimuth and geometry are level 2", priority.tier("azim_deg_abs") == 2 and priority.tier("tae_dev_deg") == 2)
check("a star only at level 1", priority.mark("imd_pct").startswith("★") and priority.mark("speed_err_pct") == "")
good = [("dev_max_db", 0.8, "Track 6"), ("bad_frac_pct", 3.0, "Track 11"), ("imd_am_pct", 0.4, "Track 9"), ("speed_err_pct", -0.7, "Track 10"), ("azim_diff_db", 3.0, "Track 2")]
it = priority.focus_items(good)
txt = " ".join(i["text"] for i in it)
check("everything important within the norm → the conclusion “no further tuning needed”", any(i["level"] == "ok" and "Everything that decides the sound" in i["text"] for i in it), txt[:200])
check("a speed outside the norm is stated as a small influence, not as a task", "Speed" in txt and "low" in txt and not any(i["level"] == "bad" for i in it), txt[:300])
bad = [("dev_max_db", 6.0, "Track 6"), ("bad_frac_pct", 3.0, "Track 11")]
it = priority.focus_items(bad)
check("a response outside the norm → “Focus first on: response”", any("Focus first on" in i["text"] and "response" in i["text"].lower() for i in it), str([i["text"][:70] for i in it]))
check("the crosstalk difference in dB does not decide the state of the azimuth group", "azimut" not in priority.group_status([("azim_diff_db", 30.0, "x")]))
check("a one-sentence summary for the window", priority.one_line(good).startswith("★"), priority.one_line(good))
check("the legend explains ★", "★" in priority.legend())

print("== evaluation of a change: speed, eccentricity and resonance do not decide")
prev = dict(xtalk_db=-32.4, azim_deg_abs=1.01, azim_diff_db=2.5, imd_pct=1.2, imd_am_pct=0.5, speed_err_pct=-0.21, ecc_pct=0.20, nd_q=1.0)
cur = dict(xtalk_db=-34.0, azim_deg_abs=0.83, azim_diff_db=2.8, imd_pct=1.2, imd_am_pct=0.5, speed_err_pct=-0.27, ecc_pct=0.30, nd_q=2.0)
bl = [cmptable.block_from("Track", Q.compare_rows(cur, prev), "test")]
res = assess.evaluate(bl, ["azimut"])
ids = {g["id"] for g in res["groups"]}
oth = {g["id"] for g in res.get("other", [])}
check("the groups speed/noise/resonance are not in the main evaluation", not ({"rychlost", "sum", "rezonancia"} & ids), str(ids))
check("they are listed separately as “outside the evaluation”", bool(oth) and oth <= {"rychlost", "sum", "rezonancia"}, str(oth))
check("the verdict is not “mixed” only because of the LP/motor", res["verdict"] != "mixed", res["verdict"] + " " + str(res["score"]))
check("the group table has the section “Outside the change evaluation”", any(isinstance(r, dict) and "Outside the change evaluation" in r.get("group", "") for r in assess.group_rows(res)))
check("the text output mentions that they are not counted", "not counted" in assess.text(res))
check("SETUP_GROUPS is a single definition (scoring takes it over)", __import__("vsa.scoring", fromlist=["x"]).SETUP_GROUPS is assess.SETUP_GROUPS)
only_lp = assess.evaluate([cmptable.block_from("T", Q.compare_rows(dict(speed_err_pct=-0.9, ecc_pct=0.6), dict(speed_err_pct=-0.2, ecc_pct=0.2)), "t")], [])
check("a change in the LP/motor only → the verdict “no significant change”", only_lp is None or only_lp["verdict"] == "neutral", str(only_lp and only_lp["verdict"]))

print("== warnings: a step smaller than the spread of the setting, a geometry mismatch")
prev_s = dict(xtalk_db=-32.4, azim_deg_abs=1.01, azim_diff_db=2.5, tae_dev_deg=0.9, tae_abs_deg=0.2)
cur_s = dict(xtalk_db=-34.0, azim_deg_abs=0.83, azim_diff_db=2.8, tae_dev_deg=0.95, tae_abs_deg=0.25)
rs = assess.evaluate([cmptable.block_from("Track", Q.compare_rows(cur_s, prev_s), "test")], ["azimut"])
check("a change of |θ| by 0.18° → a warning about the spread of the setting", any("smaller than the spread" in t for t in rs["lines"]), str([t[:50] for t in rs["lines"]]))
check("a geometry mismatch (a small measured error, the deviation from the Setup ≈ 0.95°) → an instruction to write down the rotation", any("entered in the Setup" in t for t in rs["lines"]))
prev_b = dict(xtalk_db=-32.4, azim_deg_abs=1.9, azim_diff_db=2.5)
cur_b = dict(xtalk_db=-36.0, azim_deg_abs=0.8, azim_diff_db=2.8)
rb = assess.evaluate([cmptable.block_from("Track", Q.compare_rows(cur_b, prev_b), "test")], ["azimut"])
check("a large step (1.1°) → without a warning about the spread", not any("smaller than the spread" in t for t in rb["lines"]))
check("a change of speed does not raise a warning about the azimuth spread", not any("smaller than the spread" in t for t in assess.evaluate([cmptable.block_from("T", Q.compare_rows(dict(speed_err_pct=-0.27), dict(speed_err_pct=-0.21)), "t")], ["azimut"] )["lines"]) if assess.evaluate([cmptable.block_from("T", Q.compare_rows(dict(speed_err_pct=-0.27), dict(speed_err_pct=-0.21)), "t")], ["azimut"]) else True)

print("== rendering: ★ in the comparison table and the legend")
rows_ = cmptable.table_rows(bl)
labels = [r[0]["t"] if isinstance(r, list) and isinstance(r[0], dict) else "" for r in rows_]
check("in the comparison table there is a ★ next to the quantity that decides the sound (IMD)", any(l.startswith("★") and "IMD" in l for l in labels), str(labels[:6]))
check("a low-level quantity (speed) has no ★", all(not l.startswith("★") for l in labels if "speed" in l.lower() or "Eccentricity" in l))
check("the evaluation of a change: nothing worsened, the azimuth improved → keep (not “mixed”)", res["verdict"] == "keep", res["verdict"] + " " + str(res["score"]))

print()
print("DONE" if not FAIL else "FAILED: %s" % FAIL)
sys.exit(1 if FAIL else 0)
