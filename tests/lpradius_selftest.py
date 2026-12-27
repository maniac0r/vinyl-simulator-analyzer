"""Test of version 0.9.12: the real position of a track on the record (the groove radius) from photographs of the AP Test LP instead of the time model, the correction of old history records.

Standalone:  python tests/lpradius_selftest.py     (~10 s, without recordings)"""
import json
import math
import os
import sys
import tempfile
from types import SimpleNamespace

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_")

from vsa import lpradius, crosscheck, history, geometry          # noqa: E402
from vsa.catalog import get_track                                 # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond:
        FAIL.append(name)


def near(a, b, tol):
    return a is not None and abs(a - b) <= tol


print("== the table of radii of the AP Test LP")
B = lpradius.AP_BANDS
check("16 tracks, each has an inner < outer edge", len(B) == 16 and all(i < o for i, o in B.values()))
for side, nos in (("A", range(1, 11)), ("B", range(11, 17))):
    mids = [lpradius.track_radius_mm("ap", n) for n in nos]
    check("side %s: the radius decreases with the track number (it is played from the outside inwards)" % side, all(a > b for a, b in zip(mids, mids[1:])), str([round(m, 1) for m in mids]))
    spans = [lpradius.track_span_mm("ap", n) for n in nos]
    check("side %s: the bands do not overlap" % side, all(spans[k][0] > spans[k + 1][1] for k in range(len(spans) - 1)))
check("Track 9: radius ≈ 101 mm (the time model gave 93 mm)", near(lpradius.track_radius_mm("ap", 9), 101.3, 0.3))
check("Track 10 ≈ 93 mm, Track 1 ≈ 141 mm", near(lpradius.track_radius_mm("ap", 10), 93.05, 0.3) and near(lpradius.track_radius_mm("ap", 1), 141.35, 0.3))
check("the bands of the long tracks (1, 9) are the widest - proportional to the length (≈ 120 s)", all((B[n][1] - B[n][0]) > 6.5 for n in (1, 9)) and all((B[n][1] - B[n][0]) < 4.0 for n in (2, 3, 4, 5, 6, 7, 8, 10)))
check("an unknown record / track → None, uncertainty ±5 mm", lpradius.track_radius_mm("iny", 5) is None and lpradius.track_radius_mm("ap", 99) is None
      and lpradius.sigma_mm("iny", 5) == 5.0 and lpradius.sigma_mm("ap", 9) == 1.5 and lpradius.sigma_mm("ortofon", 5) == 1.5)
check("the whole side A/B within the range of the record (the programme part 91-146 mm)", min(v[0] for v in B.values()) > 90 and max(v[1] for v in B.values()) < 146)

print("== Ortofon Test Record (a photograph of side 1)")
OB = lpradius.ORTOFON_BANDS
om = [lpradius.track_radius_mm("ortofon", n) for n in range(1, 16)]
check("15 tracks, the radius decreases with the track number, the bands do not overlap", len(OB) == 15 and all(a > b for a, b in zip(om, om[1:]))
      and all(OB[n][0] > OB[n + 1][1] for n in range(1, 15)), str([round(m, 1) for m in om]))
check("sweeps 1-4 outside (≈ 145-137 mm), tracking 9-14 about every 2 mm, square wave 15 innermost (≈ 78 mm)",
      om[0] > 136 and om[3] > 135 and all(1.2 < OB[n][1] - OB[n][0] < 2.4 for n in range(9, 15)) and near(om[14], 77.9, 0.3))
check("the gap 119-136 mm between the sweeps and the tones is empty (no track)", lpradius.ORTOFON_BLANK == (118.9, 135.7)
      and all(not (118.9 < OB[n][0] and OB[n][1] < 135.7) for n in OB))
check("tones 5-8 (≈ 5-6 mm each) and tracking T11 (70 µm) ≈ 89.4 mm", all(4.5 < OB[n][1] - OB[n][0] < 6.2 for n in range(5, 9)) and near(lpradius.track_radius_mm("ortofon", 11), 89.4, 0.2))
e5 = SimpleNamespace(track=get_track("ortofon", 5), side="A")
check("crosscheck.side_radius_mm for Ortofon Track 5 = the table", near(crosscheck.side_radius_mm(SimpleNamespace(entries=[]), e5), 116.2, 0.2))
check("the migration does not change Ortofon records (they have no IMD radius)", lpradius.migrate_records([dict(lp="ortofon", track="ortofon:5", key=dict(thd_pct=0.7))]) == 0)

print("== analysis: the track radius")
e9 = SimpleNamespace(track=get_track("ap", 9), side="A")
check("crosscheck.side_radius_mm for AP Track 9 = the table", near(crosscheck.side_radius_mm(SimpleNamespace(entries=[]), e9), 101.3, 0.3))
tx = SimpleNamespace(lp="iny", no=5)
check("for a record without a table the time model is used (None with too few tracks)", crosscheck.side_radius_mm(SimpleNamespace(entries=[]), SimpleNamespace(track=tx, match=None, fs=0)) is None)

print("== correction of old history records")
L, D, BETA = 304.8, 291.6, 18.0
r_old = 92.9
hat_old, sig_old = 0.14, 0.05
pred_old = float(geometry.tae_deg(r_old, L, D, BETA))
dev_old = abs(-hat_old - pred_old)                                   # the real δ had the sign −
rec = dict(ts="2026-12-14 20:38:59", lp="ap", track="ap:9", geom=dict(L=L, Leff=L, d=D, beta=BETA),
           key=dict(r_mm=r_old, tae_hat_deg=hat_old, tae_sig_deg=sig_old, tae_abs_deg=hat_old, tae_dev_deg=dev_old, tae_u60_cm_s=3.1, imd_pct=1.5))
rec2 = json.loads(json.dumps(rec))
other = dict(ts="x", lp="iny", track="iny:7", key=dict(r_mm=80.0, tae_hat_deg=0.3))
n = lpradius.migrate_records([rec2, other])
k = rec2["key"]
f = lpradius.track_radius_mm("ap", 9) / r_old
check("1 record is corrected, a foreign record is not changed", n == 1 and other["key"]["r_mm"] == 80.0 and other["key"]["tae_hat_deg"] == 0.3)
check("the radius in the record = the table", near(k["r_mm"], lpradius.track_radius_mm("ap", 9), 1e-6))
check("|δ| and its uncertainty were multiplied by the ratio of the radii (tg δ ∝ r)", near(k["tae_abs_deg"], hat_old * f, 0.002) and near(k["tae_sig_deg"], sig_old * f, 0.002), "%.4f %.4f" % (k["tae_abs_deg"], k["tae_sig_deg"]))
pred_new = float(geometry.tae_deg(lpradius.track_radius_mm("ap", 9), L, D, BETA))
check("the deviation from the setup was recalculated from the stored geometry", near(k["tae_dev_deg"], abs(-k["tae_abs_deg"] - pred_new), 0.005), "%.4f" % k["tae_dev_deg"])
check("the record carries a note about the correction and the other values did not change", "r_fix" in rec2 and k["imd_pct"] == 1.5 and k["tae_u60_cm_s"] == 3.1)
n2 = lpradius.migrate_records([rec2])
check("the correction is idempotent", n2 == 0)
check("a record without the key tae_* is corrected only in the radius (without an error)", lpradius.migrate_records([dict(lp="ap", track="ap:9", key=dict(r_mm=92.9))]) == 1)

print("== history: loading corrects in memory, writing makes a backup")
hp = history._path()
hp.parent.mkdir(parents=True, exist_ok=True)
hp.write_text(json.dumps([rec]), encoding="utf-8")
recs = history.load()
check("history.load() returns the record with the corrected radius", near(recs[0]["key"]["r_mm"], lpradius.track_radius_mm("ap", 9), 1e-6))
check("the file on disk is not changed yet", json.loads(hp.read_text(encoding="utf-8"))[0]["key"]["r_mm"] == r_old)
history.append_records([dict(ts="2026-12-16 12:00:00", lp="ap", track="ap:2", key=dict(xtalk_db=-36.0))])
bak = hp.with_name("history.pre-0.9.12.json")
check("the write created a backup of the original file", bak.exists() and json.loads(bak.read_text(encoding="utf-8"))[0]["key"]["r_mm"] == r_old)
saved = json.loads(hp.read_text(encoding="utf-8"))
check("the written history has the corrected radius and the new record", near(saved[0]["key"]["r_mm"], lpradius.track_radius_mm("ap", 9), 1e-6) and len(saved) == 2)

print("== calibration from the history uses the radius from the table also for old records")
kk = dict(pm_k=1e-3, pm_kq=0.0, pm_sig=1e-4, b60_sum=0.2, f1_hz=60.0, f2_hz=4000.0, r_mm=92.9, tae_hat_deg=0.1)
k1 = dict(amp_sum_pk=0.3)
old_recs = [dict(ts="2026-12-14 20:38:59", lp="ap", track="ap:9", side="A", stretch=1.0, key=kk), dict(ts="2026-12-14 20:38:59", lp="ap", track="ap:1", side="A", stretch=1.0, key=k1)]
cal = crosscheck.history_calibration(old_recs, "ap", "ap:9")
check("calibration: radius = the table (not the stored 92.9 mm), uncertainty ±1.5 mm", cal is not None and near(cal["r_mm"], 101.3, 0.3) and cal["sig_mm"] == 1.5, str(cal and (cal["r_mm"], cal["sig_mm"])))

print("== the tangential error is proportional to the radius")
from vsa import align                                              # noqa: E402
a = align.pm_tae(1e-3, 0.0, 1e-4, 0.2, 60.0, 4000.0, 93.0, 33.333, 0.3)
b = align.pm_tae(1e-3, 0.0, 1e-4, 0.2, 60.0, 4000.0, 101.3, 33.333, 0.3, sig_r_mm=1.5)
check("δ(101.3 mm)/δ(93 mm) = 101.3/93 (small angles)", near(math.tan(math.radians(b["delta_deg"])) / math.tan(math.radians(a["delta_deg"])), 101.3 / 93.0, 1e-6))
check("the systematic uncertainty from the radius decreased (±1.5 mm vs ±5 mm)", b["rel_sys"] < a["rel_sys"] and b["rel_sys"] < 0.105, "%.4f %.4f" % (a["rel_sys"], b["rel_sys"]))

print("== the clarity of the sign of the tangential error depends on the radius (Baerwald, L = 304.8 mm)")
from vsa import align                                              # noqa: E402,F811
Lg = 304.8
Dg, Bg, _ = geometry.preset_geometry(Lg, "baerwald")


def _clear(r, hid):
    pred = float(geometry.tae_deg(r, Lg, Dg, Bg))
    true = float(geometry.tae_deg(r, Lg, Dg, Bg + hid))
    return align.sign_candidates(abs(true), 0.2, pred)["clear"]


check("at 92.9 mm (the old estimate) the hidden deviation is 1.2° with a clear sign", _clear(92.9, 1.2))
check("at the real 101.3 mm the expected δ is smaller (−0.67°) → a deviation of 1.2° no longer has a clear sign (the app recommends one small step)", not _clear(101.3, 1.2))
check("at 101.3 mm the sign is clear for a deviation of 1.0°", _clear(101.3, 1.0))

print()
print("DONE" if not FAIL else "FAILED: %s" % FAIL)
sys.exit(1 if FAIL else 0)
