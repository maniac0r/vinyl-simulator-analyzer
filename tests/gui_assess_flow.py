"""GUI test of the evaluation of a change (0.8.0): the “Compare measurements” window shows the overall verdict and the groups, the choice “What you changed” recalculates it, the PDF contains
the evaluation; the Setup dialog contains the arm geometry and saves it. Requires tkinter + a display (xvfb-run -a python3.12 tests/gui_assess_flow.py)."""
import os, sys, tempfile
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
CFG = tempfile.mkdtemp(prefix="vsa_cfg_")
os.environ['VSA_CONFIG_DIR'] = CFG
import tkinter as tk
from tkinter import filedialog
from vsa import history
from vsa.gui import App, CompareDialog, SetupDialog
from vsa.model import load_setup
import vsa.gui as G
FAIL = []
def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond: FAIL.append(name)

def rec(lp, no, ts, key, side="side A (1)", f="a.flac", note="", geom=None):
    r = {"ts": ts, "lp": lp, "track": "%s:%d" % (lp, no), "file": "/x/" + f, "key": key, "side": side, "stretch": 1.0, "note": note, "ver": "0.8.0"}
    if geom is not None:
        r["geom"] = geom
    return r

g0 = dict(L=304.8, preset="baerwald", d0=291.42, b0=17.85, slide=0.0, shift=0.0, rot=0.0, d=291.42, beta=17.85, Leff=304.8)
g1 = dict(g0, rot=0.3, beta=18.15)
recs = [
    rec("ap", 2, "2026-11-25 20:00:00", {"xtalk_db": -14.0, "azim_deg_abs": 2.4, "azim_diff_db": 10.0}, f="A0.flac", geom=g0),
    rec("ap", 9, "2026-11-25 20:10:00", {"imd_pct": 3.0, "imd_am_pct": 2.5, "imd_worst_pct": 3.2}, f="A0.flac", geom=g0),
    rec("ap", 2, "2026-11-26 20:00:00", {"xtalk_db": -24.0, "azim_deg_abs": 0.8, "azim_diff_db": 2.0}, f="A1.flac", note="I turned the azimuth", geom=g0),
    rec("ap", 9, "2026-11-26 20:10:00", {"imd_pct": 6.5, "imd_am_pct": 6.0, "imd_worst_pct": 7.0}, f="A1.flac", note="I turned the azimuth", geom=g0),
    rec("ap", 9, "2026-11-27 20:10:00", {"imd_pct": 3.0, "imd_am_pct": 2.5, "imd_worst_pct": 3.2}, f="A2.flac", geom=g1),
]
history.append_records(recs)

app = App(); app.update()
dlg = CompareDialog(app); dlg.update()
# the newest measurement is B (2026-11-27), A = 2026-11-26 - only track 9 is common
txt = lambda: dlg.txt.get("1.0", "end")
check("the evaluation window is filled", len(txt().strip()) > 40, txt()[:80])
check("automatically: a geometry change from Setup is recognised", "geometry" in txt().lower(), txt()[:200])
# A = the oldest (25th), B = the middle (26th): the azimuth changed → crosstalk improved, IMD got worse
n = len(dlg.groups)
check("three measurements in the list", n == 3, str(n))
dlg.cb_a.current(2); dlg.cb_b.current(1); dlg._show(); dlg.update()
t = txt()
check("A/B = 25th and 26th: the verdict and the azimuth group are in the text", "Azimuth and crosstalk" in t and ("MIXED" in t or "THE CHANGE" in t), t[:300])
check("the note “I turned the azimuth” → the changed parameter azimuth", "azimuth" in t.split("\n")[1].lower() if len(t.split("\n")) > 1 else False, t[:200])
check("the azimuth ⇄ VTA coupling in the text", "azimuth ⇄ VTA" in t, t[-600:])
# manual selection
for name, tag in dlg.chg_names:
    if tag == "vta":
        dlg.chg_var.set(name)
dlg._assess(); dlg.update()
check("a manual selection of VTA recalculates the evaluation", "VTA / arm height" in txt().split("\n")[1] and dlg.assessment["declared"] == ["vta"], txt()[:200])
# PDF
out = os.path.join(CFG, "cmp.pdf")
G.filedialog.asksaveasfilename = lambda **k: out
dlg.save_pdf(); dlg.update()
check("the comparison PDF was created", os.path.exists(out) and os.path.getsize(out) > 4000, str(os.path.exists(out) and os.path.getsize(out)))
try:
    import pypdf
    tx = " ".join(p.extract_text() for p in pypdf.PdfReader(out).pages)
    check("the PDF contains the evaluation of the change and the table", "Evaluation of the" in tx and "Measured quantities" in tx, tx[:120])
except ImportError:
    print("   (pypdf is not available)")
dlg.destroy()

# setup: arm geometry
s = load_setup()
s.arm_eff_length_mm = 304.8
G.save_setup(s)
app.setup = s
sd = SetupDialog(app); sd.update()
check("the dialog has the fields preset, shift and rotation", all(k in sd.vars for k in ("align_preset", "geom_slide_mm", "geom_shift_mm", "geom_rot_deg", "arm_pivot_dist_mm", "arm_offset_deg")))
check("the description of the geometry is displayed (overhang ≈ 13.4 mm, β ≈ 17.85°)", "13.38" in sd.lbl.cget("text") and "17.85" in sd.lbl.cget("text"), sd.lbl.cget("text"))
sd.vars["geom_rot_deg"].set("0.3"); sd.update()
check("rotating by 0.3° changes the angle β in the description to 18.15°", "18.15" in sd.lbl.cget("text"), sd.lbl.cget("text"))
sd.vars["align_preset"].set("Löfgren B"); sd.update()
check("Löfgren B changes the overhang", "13.38" not in sd.lbl.cget("text"), sd.lbl.cget("text"))
sd.vars["align_preset"].set("Custom (I enter the distance and the angle)"); sd.update()
check("custom without values: a prompt to fill in", "enter both the pivot-to-spindle distance and the" in sd.lbl.cget("text"), sd.lbl.cget("text"))
sd.vars["arm_pivot_dist_mm"].set("291.6"); sd.vars["arm_offset_deg"].set("17.9"); sd.update()
check("custom with values: overhang 13.2 mm", "13.20" in sd.lbl.cget("text") or "13.2" in sd.lbl.cget("text"), sd.lbl.cget("text"))
sd.save(); app.update()
s2 = load_setup()
check("the saved setup contains the geometry", s2.align_preset == "custom" and abs(s2.arm_pivot_dist_mm - 291.6) < 1e-9 and abs(s2.geom_rot_deg - 0.3) < 1e-9,
      str((s2.align_preset, s2.arm_pivot_dist_mm, s2.geom_rot_deg)))
app.destroy()
print()
print("DONE" if not FAIL else "FAILURES: %s" % FAIL)
sys.exit(1 if FAIL else 0)
