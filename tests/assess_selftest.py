"""Test of the evaluation of a setup change (assess, 0.8.0): levels by thresholds, group scores, the verdict keep/revert/mixed, couplings (VTA ⇄ azimuth …),
finding out what was changed (note, geometry), rendering into the PDF. Fast (seconds), without recordings."""
import os, sys, tempfile
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_")
from vsa import assess, quantities as Q, cmptable, report
FAIL = []


def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond:
        FAIL.append(name)


def blocks(cur, prev, title="Track"):
    rows = Q.compare_rows(cur, prev)
    return [cmptable.block_from(title, rows, "test")]


print("== levels by thresholds")
check("crosstalk −30 dB within the norm", assess.level("xtalk_db", -30.0) == "ok")
check("crosstalk −18 dB elevated", assess.level("xtalk_db", -18.0) == "warn")
check("crosstalk −10 dB outside the norm", assess.level("xtalk_db", -10.0) == "bad")
check("separation 30 dB within the norm (more = better)", assess.level("sep_mid_db", 30.0) == "ok" and assess.level("sep_mid_db", 10.0) == "bad")
check("the speed deviation is taken in absolute value", assess.level("speed_err_pct", -0.3) == "ok" and assess.level("speed_err_pct", -2.0) == "bad")
check("a quantity without thresholds has no level", assess.level("hf_peak_hz", 1.0) is None)

print("== azimuth: crosstalk improved, the rest unchanged → keep")
prev = dict(xtalk_db=-14.0, azim_deg_abs=2.4, azim_diff_db=10.0, imd_pct=3.0, imd_am_pct=2.5, thd_pct=0.4)
cur = dict(xtalk_db=-24.0, azim_deg_abs=0.8, azim_diff_db=2.0, imd_pct=3.0, imd_am_pct=2.5, thd_pct=0.4)
r = assess.evaluate(blocks(cur, prev), ["azimut"], ["entered"])
g = {x["id"]: x for x in r["groups"]}
check("verdict = keep", r["verdict"] == "keep", r["verdict"] + " " + str(r["score"]))
check("the azimuth group improved markedly", g["azimut"]["score"] > 0.5, str(g["azimut"]["score"]))
check("the VTA group did not change", abs(g["vta"]["score"]) < 0.05, str(g["vta"]["score"]))
check("the azimuth is within the norm after the change", g["azimut"]["level"] in ("ok", "warn"), str(g["azimut"]["level"]))

print("== azimuth improved, but IMD (AM) got worse → mixed + the azimuth ⇄ VTA coupling")
cur2 = dict(cur, imd_pct=6.5, imd_am_pct=6.0, imd_worst_pct=7.0)
prev2 = dict(prev, imd_worst_pct=3.2)
r = assess.evaluate(blocks(cur2, prev2), ["azimut"])
check("the verdict is not “keep without reservations” - the VTA group got markedly worse", r["verdict"] in ("mixed", "keep"), r["verdict"] + " " + str(r["score"]))
check("mixed when the deterioration of VTA is large (outside the norm)", r["verdict"] == "mixed", r["verdict"])
check("the explanation mentions the azimuth ⇄ VTA coupling", any("azimuth ⇄ VTA" in t for t in r["lines"]), str(r["lines"]))
check("the next step recommends not reverting the change without confirmation", any("Do not revert" in t for t in r["steps"]), str(r["steps"]))

print("== VTA changed: the azimuth got worse → the coupling from AnalogMagik (not a VTA error)")
prev3 = dict(xtalk_db=-28.0, azim_deg_abs=0.5, azim_diff_db=1.0, imd_pct=4.0, imd_am_pct=3.5, imd_worst_pct=4.2)
cur3 = dict(xtalk_db=-16.0, azim_deg_abs=1.8, azim_diff_db=8.0, imd_pct=1.2, imd_am_pct=0.9, imd_worst_pct=1.4)
r = assess.evaluate(blocks(cur3, prev3), ["vta"])
check("the IMD improvement is in the VTA group", {x["id"]: x for x in r["groups"]}["vta"]["score"] > 0.4)
check("the azimuth deterioration is in the azimuth group", {x["id"]: x for x in r["groups"]}["azimut"]["score"] < -0.4)
check("the text talks about verifying the azimuth after the VTA change", any("Change the VTA" in t for t in r["lines"]), str(r["lines"][:2]))
check("the text mentions that the azimuth got worse after VTA as expected", any("expected coupling" in t for t in r["lines"]))
check("the verdict is not “revert” (the worsened azimuth is fine-tuned)", r["verdict"] != "revert", r["verdict"] + " " + str(r["score"]))

print("== everything worse → revert")
prev4 = dict(xtalk_db=-25.0, azim_deg_abs=0.6, azim_diff_db=1.5, imd_pct=1.0, imd_am_pct=0.8, thd_pct=0.2)
cur4 = dict(xtalk_db=-12.0, azim_deg_abs=2.6, azim_diff_db=9.0, imd_pct=4.0, imd_am_pct=3.5, thd_pct=0.9)
r = assess.evaluate(blocks(cur4, prev4), ["azimut"])
check("verdict = revert", r["verdict"] == "revert", r["verdict"] + " " + str(r["score"]))
check("the overall score is negative", r["score"] < -0.2)
check("the recommendation mentions reverting the change", any("revert" in t.lower() for t in r["steps"]))

print("== changes only within the norm have a small weight (distinguished from a change from outside the norm)")
a = assess.evaluate(blocks(dict(xtalk_db=-32.0), dict(xtalk_db=-27.0)), ["azimut"])
b = assess.evaluate(blocks(dict(xtalk_db=-17.0), dict(xtalk_db=-12.0)), ["azimut"])
sa = {x["id"]: x for x in a["groups"]}["azimut"]["score"]
sb = {x["id"]: x for x in b["groups"]}["azimut"]["score"]
check("an improvement from −12 to −17 dB (outside the norm) has a larger score than −27 → −32 dB (already within the norm)", sb > sa, "%.2f vs %.2f" % (sb, sa))

print("== no change → neutral; noise does not change the verdict")
r = assess.evaluate(blocks(dict(xtalk_db=-25.0, imd_pct=1.0, thd_pct=0.2), dict(xtalk_db=-25.2, imd_pct=1.02, thd_pct=0.21)), [])
check("neutral", r["verdict"] == "neutral", r["verdict"] + " " + str(r["score"]))

print("== what was changed - an estimate if the user did not enter it")
r = assess.evaluate(blocks(cur, prev), [])
check("estimate = azimut", r["declared"] == ["azimut"] and r["inferred"], str(r["declared"]))
check("the text contains a warning that it is an estimate", any("did not enter" in t for t in r["lines"]))

print("== what was changed - from the note and from the geometry")
t, w = assess.detect_change("I raised VTA by 0.5 mm, then azimuth", None, None)
check("note: both VTA and azimuth", set(t) == {"vta", "azimut"}, str(t))
t, w = assess.detect_change("", dict(rot=0.3, slide=0.0, shift=0.0), dict(rot=0.0, slide=0.0, shift=0.0))
check("a change of rotation in Setup = geometry", t == ["geometria"] and "rotation" in w[0], str(w))
t, w = assess.detect_change("", dict(rot=0.0, slide=0.5, shift=0.0), dict(rot=0.0, slide=0.5, shift=0.0))
check("without a change of geometry and without a note = nothing", t == [])
t, w = assess.detect_change("changed the tracking force to 1.9 g and the anti-skating", None, None)
check("note: tracking force and anti-skating", set(t) == {"vtf", "antiskate"}, str(t))

print("== geometry: the rotation got closer, tracking worse → the coupling to anti-skating")
prev5 = dict(tae_dev_deg=0.9, bad_frac_pct=3.0, onset_diff_abs=1.0)
cur5 = dict(tae_dev_deg=0.1, bad_frac_pct=25.0, onset_diff_abs=4.5)
r = assess.evaluate(blocks(cur5, prev5), ["geometria"])
check("coupling geometry → anti-skating", any("anti-skating" in t for t in r["lines"]), str(r["lines"]))

print("== IMD: a change in PM only (geometry) must not worsen the VTA group")
prevp = dict(imd_pct=0.44, imd_worst_pct=0.5, imd_am_pct=0.0, imd_pm_pct=0.44)
curp = dict(imd_pct=1.11, imd_worst_pct=1.2, imd_am_pct=0.0, imd_pm_pct=1.11)
r = assess.evaluate(blocks(curp, prevp), ["geometria"])
check("the VTA group is not in the evaluation (AM did not change)", r is None or "vta" not in {g["id"] for g in r["groups"]} or abs({g["id"]: g for g in r["groups"]}["vta"]["score"]) < 0.05)
prevq = dict(imd_pct=1.0, imd_worst_pct=1.1)            # old records without a decomposition: the total IMD is used
curq = dict(imd_pct=3.0, imd_worst_pct=3.3)
r = assess.evaluate(blocks(curq, prevq), ["vta"])
check("without the AM/PM decomposition the total IMD is used as VTA", r is not None and {g["id"]: g for g in r["groups"]}["vta"]["score"] < -0.5)

print("== the text of a track (history.compare): a change of IMD in the PM component only does not say “revert VTA”")
import types
from vsa import history
from vsa.catalog import get_track
from vsa.model import Result
tr = get_track("ap", 9)


def cmp_txt(cur_key, prev_key):
    res = Result(track=tr, audio=types.SimpleNamespace(stretch=1.0, path="x.wav"))
    res.key = dict(cur_key)
    res.primary = ("imd_pct", "IMD (mean L/R)", "%", True)
    res.side_label = ""
    res.created = "2026-11-29 12:00:00"
    history.compare(res, [{"ts": "2026-11-28 12:00:00", "track": tr.key, "key": prev_key, "ver": "0.8.0", "stretch": 1.0, "file": "a.wav"}])
    return " ".join(res.history_cmp) + " || " + " ".join(f.text for f in res.findings)


txt = cmp_txt(curp, prevp)
check("PM-only deterioration: the text speaks of the geometry and does not urge reverting VTA", "PHASE" in txt and "Revert the last change" not in txt and "DETERIORATION" in txt, txt[:300])
txt = cmp_txt(dict(imd_pct=3.0, imd_am_pct=2.9, imd_pm_pct=0.5), dict(imd_pct=1.0, imd_am_pct=0.9, imd_pm_pct=0.5))
check("AM deterioration: the original recommendation stays", "Revert the last change" in txt and "PHASE" not in txt, txt[:300])
txt = cmp_txt(dict(imd_pct=3.0), dict(imd_pct=1.0))
check("without a decomposition in the history: the original behaviour", "Revert the last change" in txt and "of which AM" not in txt)

print("== rendering into PDF and text")
class FakeFlow:
    def __init__(self):
        self.n = 0
        self.rows = 0
    def heading(self, t):
        self.n += 1
    def para(self, t, **k):
        assert isinstance(t, str) and t
        self.n += 1
    def table(self, cols, rows):
        assert all(len(x) == len(cols) for x in rows)
        self.rows += len(rows)
        assert abs(sum(c[1] for c in cols) - 7.07) < 0.02, sum(c[1] for c in cols)
r = assess.evaluate(blocks(cur2, prev2), ["azimut"])
ff = FakeFlow()
assess.add_section(ff, r)
check("add_section renders the heading, the paragraphs and the table of groups", ff.n >= 5 and ff.rows == len(r["groups"]), "%d %d" % (ff.n, ff.rows))
ff = FakeFlow()
assess.add_section(ff, None)
check("without a comparison only a note is printed", ff.n == 2)
tx = assess.text(r)
check("the text output contains the verdict and the groups", "MIXED" in tx and "Azimuth and crosstalk" in tx and "1." in tx)
check("evaluate(no blocks) = None", assess.evaluate([]) is None and assess.text(None).startswith("There is nothing"))

print("== real rendering via Flow into a PDF")
from vsa.report import Flow
ga = dict(lp="ap", recs={}, ts="2026-11-28 12:00:00", file="a.wav")
fl = Flow(running="test - assess")
fl.title("Test of the change evaluation")
assess.add_section(fl, r)
out = os.path.join(tempfile.mkdtemp(prefix="vsa_pdf_"), "t.pdf")
report.save_pdf(fl.figs, out)
check("the PDF with the evaluation was created", os.path.getsize(out) > 3000, str(os.path.getsize(out)))
print("   PDF:", out)

print()
print("DONE" if not FAIL else "FAILURES: %s" % FAIL)
sys.exit(1 if FAIL else 0)
