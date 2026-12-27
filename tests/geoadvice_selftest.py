"""Test of the recommendation for adjusting the arm geometry and the tangential error from a standalone Track 9 (0.9.1).

The fast part (seconds): the mathematics of the recommendation (signs, equivalent interventions, the remainder elsewhere in the groove), the texts (direction of rotation, shifting the base).
The E2E part (--e2e, ~3-4 min): a synthetic Test LP with an inserted tangential error - analysis of a whole side A (calibration and radius into the history), then a STANDALONE
Track 9 (cut out/regenerated): the angle is found from the history, independent of gain, differential verification after a geometry change, behaviour without a history.

python tests/geoadvice_selftest.py [--e2e]"""
import math
import os
import re
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
CFG = tempfile.mkdtemp(prefix="vsa_cfg_")
os.environ["VSA_CONFIG_DIR"] = CFG

import numpy as np                       # noqa: E402
from vsa import geometry as G, geoadvice as GA   # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond:
        FAIL.append(name)


def near(a, b, tol):
    return abs(a - b) <= tol


L = 304.8
D0, B0, _ = G.preset_geometry(L, "baerwald")

print("== recommendation: signs and equivalent interventions")
for r in (66.0, 93.0, 120.0, 140.0):
    for diff in (-1.17, -0.4, 0.6, 2.7):
        adv = GA.advise(L, D0, B0, r, diff)
        # real state: β shifted so that δ(r) = expected + diff (cause = rotation); the intervention = rotation only
        pred = float(G.tae_deg(r, L, D0, B0))
        b_true = B0 + (pred - (pred + diff))        # δ(r) = δ0 − Δβ  ⇒ Δβ = −diff
        b_true = B0 - diff
        t_true = float(G.tae_deg(r, L, D0, b_true))
        ok1 = near(t_true, pred + diff, 1e-9)
        after = float(G.tae_deg(r, L, D0, b_true + adv["rot_only"]))
        check("r = %3.0f, deviation %+.2f°: rotation only (%+.2f°) returns δ to the expected value" % (r, diff, adv["rot_only"]), ok1 and near(after, pred, 1e-9), "%.5f" % (after - pred))
        # cause = distance d: the real d_a = d − slide_only (δ(r) = before + diff), the intervention = shifting the base by slide_only
        da = D0 - adv["slide_only"]
        t_d = float(G.tae_deg(r, L, da, B0))
        after_d = float(G.tae_deg(r, L, da + adv["slide_only"], B0))
        check("   base shift only (%+.2f mm) - in the linear estimate an error < 0.03° at the deviation %+.2f°" % (adv["slide_only"], diff), near(t_d, pred + diff, 0.03) and near(after_d, float(G.tae_deg(r, L, D0, B0)), 1e-9),
              "δ(d_a) − (pred + diff) = %+.4f" % (t_d - pred - diff))
        for dd in (-2.0, -0.7, 0.9):
            rot = GA.rot_for(adv, dd)
            rs = GA.residual_after(adv, dd, rot, e_d_true=0.0)
            check("   combination: base shift %+.1f mm + rotation %+.2f° returns δ(r) (|remainder| < 0.03°)" % (dd, rot), abs(rs["at_r"]) < 0.03, "%+.4f" % rs["at_r"])
adv = GA.advise(L, D0, B0, 93.0, -1.17)
check("deviation −1.17° at 93 mm: rotation counter-clockwise 1.17°, base towards the spindle by 1.90 mm", near(adv["rot_only"], -1.17, 1e-9) and near(adv["slide_only"], -1.899, 0.01), "%.3f / %.3f" % (adv["rot_only"], adv["slide_only"]))
check("sensitivity ∂δ/∂d at 93 mm = −0.616 °/mm", near(adv["sd"], -0.616, 0.002))
rs = GA.residual_after(adv, 0.0, adv["rot_only"], e_d_true=adv["slide_only"])
check("if the cause is the distance but the rotation is applied: the remainder elsewhere ≈ 0.65° (the value of the recommendation agrees with the direct calculation)", near(rs["max_other"], adv["resid_wrong"], 0.02) and near(rs["at_r"], 0.0, 1e-6),
      "%.3f vs %.3f v %.0f mm" % (rs["max_other"], adv["resid_wrong"], rs["where"]))
check("the remainder elsewhere is smaller than the whole deviation (an intervention by rotation does not make the state worse than doing nothing)", adv["resid_wrong"] < abs(adv["diff"]))
adv2 = GA.advise(L, D0, B0, 93.0, 0.3)
check("a small deviation (0.3°) is explainable by the error of d alone within the accuracy of the setup (±0.5 mm → ±0.31°)", adv2["d_plausible"] and adv["d_plausible"] is False)
txt = GA.advice_lines(adv, -0.80, -1.97, 2.77, "L = 304.8 mm")
check("the recommendation has two paragraphs", len(txt) == 2)
check("direction: deviation −1.17° → ‘counter-clockwise’ and the base ‘towards the spindle’", "counter-clockwise" in txt[0] and "towards the platter spindle" in txt[1], txt[0][:200])
check("after a half step |δ| ≈ 1.39° is expected (the correct sign) and ≈ 2.55° (the opposite)", "1.39°" in txt[0] and re.search(r"2\.5[56]°", txt[0]) is not None)
check("with the opposite sign: rotate by 2.77° clockwise from the original position", "2.77° clockwise from the original position" in txt[0])
check("the correction is not written into the Setup", "Do NOT enter" in txt[0])
check("formula: rotation [°] = −1.17 − 0.62 × base shift", "−1.17 − 0.62 ×" in txt[1], txt[1][:200])
adv3 = GA.advise(L, D0, B0, 93.0, 0.8)
txt3 = GA.advice_lines(adv3, -0.80, 0.0, None, "L = 304.8 mm")
check("a positive deviation: clockwise and the base away from the spindle", "clockwise" in txt3[0] and "away from the platter spindle" in txt3[1])
check("the sign determined by a differential measurement: no verification at half", "first half" not in txt3[0] and "Do NOT enter" in txt3[0])
un = GA.unsure_lines(adv3, -0.80, -2.4, "L = 304.8 mm")
check("an uncertain sign: one small step (0.3°) and writing it into Setup", len(un) == 1 and "ONE small step" in un[0] and "0.30°" in un[0] and "enter it in the Setup" in un[0])

# ====================================================================== E2E
if "--e2e" in sys.argv:
    import time
    import soundfile as sf
    from vsa import synth, crosscheck, history, core, align
    from vsa.catalog import get_track
    from vsa.model import Setup
    from vsa.sidejob import run_side_job
    print("== E2E: a whole side A → a standalone Track 9")
    tmp = tempfile.mkdtemp(prefix="vsa_geo2_")
    t0 = time.time()
    FS = 48000
    s1 = Setup(arm_eff_length_mm=L, rpm=33.333)
    HID = 1.0                                                        # the real cartridge is rotated by 1.0° MORE clockwise than was entered ⇒ δ is 1.0° SMALLER (diff = −1.0°)
    # (0.9.12: Track 9 lies at ≈ 101 mm, not at 93 mm; the expected δ is smaller there (−0.67° instead of −0.80°) and a hidden deviation above ≈ 1.05° no longer gives a “clear” sign - see lpradius_selftest)
    tae_true = dict(L=L, d=D0, beta=B0 + HID, pol=1.0)
    p = os.path.join(tmp, "ap_full.flac")
    synth.synth_lp("ap", p, fs=FS, bits=24, tae=tae_true)
    run = run_side_job([(p, ["A"])], "ap", s1, os.path.join(tmp, "side.pdf"), progress=lambda m: None)
    it = next((i for i in crosscheck.cross_items(run, s1) if i.topic == "geometry"), None)
    check("a whole side: the item Arm geometry has an estimate and a recommendation", it is not None and "hat" in it.data and any("recommended intervention" in a for a in it.actions),
          "" if it else "missing")
    r_side = it.data["r_mm"]
    pred = float(G.tae_deg(r_side, L, D0, B0))
    true = float(G.tae_deg(r_side, L, D0, B0 + HID))
    diff_side = it.data["diff"]
    check("a whole side: the deviation from the setup ≈ −1.0° (a clear sign → recommendation: rotate counter-clockwise)", near(diff_side, -HID, 0.1) and it.data["clear"] and any("counter-clockwise" in a for a in it.actions),
          "%.3f" % diff_side)
    recs = history.load()
    r9 = [r for r in recs if r["track"] == "ap:9"][-1]
    check("the history has for T9 the radius, the estimate and a geometry snapshot", "r_mm" in r9["key"] and "tae_hat_deg" in r9["key"] and r9.get("geom", {}).get("L") == L)
    cal = crosscheck.history_calibration(recs, "ap", "ap:9")
    check("the calibration from the history exists (1 measurement of a whole side), the radius agrees with the position of the track", cal is not None and cal["n"] == 1 and near(cal["r_mm"], r_side, 0.01),
          str(cal))

    plan = synth.build_plan("ap")
    synth._apply_tae(plan, tae_true)
    t9plan = next(s for s in plan if s.kind == "track" and s.side == "A" and s.no == 9)
    ref = synth._amp_ref(synth.REF_DBFS)

    def t9_file(tag, tae, gain=1.0):
        pl = synth.build_plan("ap")
        synth._apply_tae(pl, tae)
        s = next(x for x in pl if x.kind == "track" and x.side == "A" and x.no == 9)
        n = int(round(s.dur * FS))
        x = synth.make_source(s, FS, ref, 1)[0](0, n)
        rng = np.random.default_rng(3)
        lsb = 1.0 / float(2 ** 23)
        x = np.clip(gain * x + (rng.random(x.shape) - rng.random(x.shape)) * lsb, -1.0, 1.0 - lsb)
        pth = os.path.join(tmp, "t9_%s.flac" % tag)
        sf.write(pth, x, FS, subtype="PCM_24")
        return pth

    tr9 = get_track("ap", 9)
    # --- 1) a standalone Track 9 with the same geometry as the whole side
    res1 = core.run_analysis(t9_file("a", tae_true), tr9, s1, note="standalone T9")
    k1 = res1.key
    check("standalone T9: |δ| agrees with the inserted error (±0.1°) without Track 1 in the file", "tae_abs_deg" in k1 and near(k1["tae_abs_deg"], abs(true), 0.1),
          "estimate %.3f, inserted %.3f" % (k1.get("tae_abs_deg", float("nan")), abs(true)))
    check("   agrees with the estimate from the whole side (±0.05°)", near(k1.get("tae_abs_deg", 99), it.data["dabs"], 0.05), "%.3f vs %.3f" % (k1.get("tae_abs_deg", float("nan")), it.data["dabs"]))
    check("   radius from the history", near(k1.get("r_mm", 0), r_side, 0.01))
    check("   the report has the |δ| metric, a note about the geometry and a recommended intervention", any("Tangential error" in m.name for m in res1.metrics) and any("Tonearm geometry" in t for _, t in res1.notes)
          and any("recommended intervention" in a for a in res1.actions) and any("Tonearm geometry" in f.text for f in res1.findings))
    check("   the deviation from the setup ≈ −1.0° and the recommendation is a rotation counter-clockwise",
          near(res1.geo_info["diff"], -HID, 0.1) and any("counter-clockwise" in a for a in res1.actions), "%.3f" % res1.geo_info["diff"])
    rec1 = [r for r in history.load() if r["track"] == "ap:9"][-1]
    check("   the record in the history carries tae_* and r_mm", all(k in rec1["key"] for k in ("tae_hat_deg", "tae_abs_deg", "r_mm", "tae_u60_cm_s")))
    # --- 2) independence of gain (+6 dB, −4 dB)
    for g_db in (6.0, -4.0):
        res_g = core.run_analysis(t9_file("g%d" % g_db, tae_true, gain=10 ** (g_db / 20)), tr9, s1, record_history=False)
        check("a gain of %+.0f dB does not carry into the angle (difference < 0.05°)" % g_db, near(res_g.key.get("tae_abs_deg", 99), k1["tae_abs_deg"], 0.05),
              "%.3f vs %.3f" % (res_g.key.get("tae_abs_deg", float("nan")), k1["tae_abs_deg"]))
    # --- 3) geometry exactly as set → fine, without an intervention
    res_ok = core.run_analysis(t9_file("ok", dict(L=L, d=D0, beta=B0, pol=1.0)), tr9, s1, record_history=False)
    check("geometry as set: ‘is fine’, the deviation within the uncertainty, no intervention", res_ok.geo_info.get("opts") is None and abs(res_ok.geo_info["diff"]) < 0.25
          and not any("recommended intervention" in a for a in res_ok.actions) and any(f.level == "ok" and "Tonearm geometry" in f.text for f in res_ok.findings),
          "diff %.3f" % res_ok.geo_info["diff"])
    # --- 4) differential verification: the cartridge was physically rotated by +0.3° (cw) and entered in Setup → the polarity and the sign are unambiguous
    s2 = Setup(arm_eff_length_mm=L, rpm=33.333, geom_rot_deg=0.3)
    res2 = core.run_analysis(t9_file("step", dict(L=L, d=D0, beta=B0 + 0.3 + HID, pol=1.0)), tr9, s2, record_history=False)
    dres = res2.geo_info.get("dres")
    check("after the entered step +0.3° the differential verification is evaluated and clear", dres is not None and dres["clear"], str(dres))
    check("   the deviation from the entered (already with the step) setup stays ≈ −1.0° (the written step = a deliberate change; the hidden deviation does not change)", near(res2.geo_info["diff"], -HID, 0.1), "%.3f" % res2.geo_info["diff"])
    check("   with a certain sign the recommendation does not ask for verification at half", not any("first half" in a for a in res2.actions) and any("counter-clockwise" in a for a in res2.actions))
    # --- 5) a correction physically made according to the recommendation (WITHOUT writing into Setup): δ agrees with the setup
    res3 = core.run_analysis(t9_file("fixed", dict(L=L, d=D0, beta=B0, pol=1.0)), tr9, s1, record_history=False)
    check("after the correction (a rotation by the recommended angle, not written) the deviation comes out ≈ 0 and the message ‘is fine’", abs(res3.geo_info["diff"]) < 0.25 and res3.geo_info.get("opts") is None,
          "diff %.3f" % res3.geo_info["diff"])
    # --- 5b) a small deviation (+0.6°) → the sign from a single measurement uncertain → one small step
    res_u = core.run_analysis(t9_file("unsure", dict(L=L, d=D0, beta=B0 - 0.6, pol=1.0)), tr9, s1, record_history=False)
    check("a small hidden deviation (+0.6°): the sign is uncertain → a recommendation of one small step with writing into Setup", not res_u.geo_info["clear"] and any("ONE small step" in a for a in res_u.actions)
          and near(res_u.geo_info["diff"], 0.6, 0.15), "diff %.3f clear %s" % (res_u.geo_info["diff"], res_u.geo_info["clear"]))
    # --- 6) without a history
    saved = history.load()
    import json
    hp = history._path()
    hp.write_text("[]", encoding="utf-8")
    res_n = core.run_analysis(t9_file("nohist", tae_true), tr9, s1, record_history=False)
    check("without a history: no angle, an explanation of what to do (analyse a whole side A)", "tae_abs_deg" not in res_n.key and any("Analyse the whole side A once" in t for _, t in res_n.notes),
          str([t[:60] for _, t in res_n.notes]))
    hp.write_text(json.dumps(saved), encoding="utf-8")
    # --- 7) history: a different speed (45) or a foreign side does not calibrate
    check("the calibration is not found for a different speed (stretch 1.35)", crosscheck.history_calibration(history.load(), "ap", "ap:9", stretch=1.35) is None)
    check("E2E took a reasonable time", time.time() - t0 < 900, "%.0f s" % (time.time() - t0))

print("\nDONE:", "ALL OK" if not FAIL else "FAILURES: %s" % FAIL)
sys.exit(1 if FAIL else 0)
