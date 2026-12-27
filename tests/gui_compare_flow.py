"""GUI test of the “Compare measurements” window: selecting any two measurements from the history, coloured rows (green = better, red = worse), the track filter,
swapping A/B, saving the PDF. Requires tkinter + a display (Linux: xvfb-run -a python3.12 tests/gui_compare_flow.py)."""
import os, sys, tempfile
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
CFG = tempfile.mkdtemp(prefix="vsa_cfg_")
os.environ['VSA_CONFIG_DIR'] = CFG
import tkinter as tk
from tkinter import filedialog
from vsa import history
from vsa.gui import App, CompareDialog
import vsa.gui as G
FAIL = []
def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond: FAIL.append(name)

def rec(lp, no, ts, key, side="", f="a.flac", note="", stretch=1.0):
    return {"ts": ts, "lp": lp, "track": "%s:%d" % (lp, no), "file": "/x/" + f, "key": key, "side": side, "stretch": stretch, "note": note, "ver": "0.6.3"}

recs = []
# three measurements of side A (VTA: 3 settings) - tracks 1 (tone) and 9 (IMD)
for i, (imd, bal, thd) in enumerate(((0.80, 0.40, 0.20), (0.50, 0.30, 0.10), (0.65, 0.10, 0.12))):
    ts0 = "2026-11-2%d 20:00:" % (5 + i)
    recs.append(rec("ap", 1, ts0 + "00", {"balance_abs": bal, "thd_pct": thd, "phase_deg": 0.4}, "side A (1)", "A%d.flac" % i, note="VTA %d" % i))
    recs.append(rec("ap", 9, ts0 + "30", {"imd_pct": imd, "imd_worst_pct": imd + 0.1}, "side A (1)", "A%d.flac" % i))
# ortofon: a standalone measurement of one track
recs.append(rec("ortofon", 5, "2026-11-27 10:00:00", {"xtalk_db": -25.0}, "side A", "o.flac"))
history.append_records(recs)

app = App(); app.update()
dlg = CompareDialog(app); dlg.update()
check("the default LP = the first (AP) and 3 measurements are displayed", dlg.lp_var.get().startswith("Ultimate") and len(dlg.groups) == 3, str(len(dlg.groups)))
check("B = the newest measurement, A = the previous one", dlg.cb_b.current() == 0 and dlg.cb_a.current() == 1)
kids = dlg.tv.get_children()
check("the table has 2 groups (track 1 and track 9)", len(kids) == 2, str([dlg.tv.item(k, "text") for k in kids]))
def row(label):
    for g in dlg.tv.get_children():
        for r in dlg.tv.get_children(g):
            if dlg.tv.item(r, "text") == label:
                return dlg.tv.item(r, "values"), dlg.tv.item(r, "tags")
    return None, None
v, t = row("IMD (mean L/R)")
check("IMD 0.50 → 0.65 = worse (red)", v is not None and t == ("worse",) and v[4] == "worse" and v[1] == "0.500" and v[2] == "0.650", str((v, t)))
v, t = row("Channel balance |L−R|")
check("balance 0.30 → 0.10 = better (green)", t == ("better",) and v[4] == "better", str((v, t)))
v, t = row("THD (worse channel)")
check("THD 0.100 → 0.120 = no change (within the noise)", t == ("same",), str((v, t)))
check("the summary contains the counts", "Better: 1" in dlg.lbl.get() and "Worse: 2" in dlg.lbl.get() and "Unchanged: 2" in dlg.lbl.get(), dlg.lbl.get())
# any pair: A = the oldest (VTA 0), B = the newest (VTA 2)
dlg.cb_a.current(2); dlg.cb_b.current(0); dlg._show(); dlg.update()
v, t = row("IMD (mean L/R)")
check("A = the oldest, B = the newest: IMD 0.80 → 0.65 = better", t == ("better",) and v[1] == "0.800" and v[2] == "0.650", str((v, t)))
# swap
dlg._swap(); dlg.update()
v, t = row("IMD (mean L/R)")
check("after the swap the measurements are ordered by time (A older, B newer)", v[1] == "0.800" and v[2] == "0.650" and t == ("better",), str((v, t)))
# A = B
dlg.cb_a.current(0); dlg.cb_b.current(0); dlg._show()
check("the same measurement A = B: an empty table and a prompt", not dlg.tv.get_children() and "two different measurements" in dlg.lbl.get(), dlg.lbl.get())
# track filter
dlg.cb_a.current(1); dlg.cb_b.current(0)
tn = [k for k in dlg.trk_names if k.startswith("Track 9")][0]
dlg.trk_var.set(tn); dlg._on_track(); dlg.update()
check("a filter on track 9: one group", len(dlg.tv.get_children()) == 1 and dlg.tv.item(dlg.tv.get_children()[0], "text").startswith("Track 9"))
# saving the PDF
out = os.path.join(CFG, "cmp.pdf")
opened = []
G.filedialog.asksaveasfilename = lambda **kw: out
G.open_path = lambda p: opened.append(p) or True
dlg.save_pdf()
ok = os.path.exists(out) and os.path.getsize(out) > 3000
check("the comparison PDF was saved and opened", ok and opened == [out], str(os.path.getsize(out)) if os.path.exists(out) else "missing")
if ok:
    from pypdf import PdfReader
    txt = " ".join(p.extract_text() or "" for p in PdfReader(out).pages)
    check("the PDF contains IMD and the word better/worse", "IMD" in txt and ("better" in txt or "worse" in txt), txt[:80].replace("\n", " "))
# another LP without a history
dlg.lp_var.set([k for k in dlg.lps if k.startswith("Ortofon")][0]); dlg._load(); dlg.update()
check("Ortofon: one measurement → a prompt, nothing in the table", len(dlg.groups) == 1 and not dlg.tv.get_children())
dlg.lp_var.set(list(dlg.lps)[0]); dlg._load()
# dark mode - the dialog must be openable
app.apply_theme(True); app.update()
d2 = CompareDialog(app); d2.update()
check("dark mode: the dialog opens and has rows", len(d2.tv.get_children()) == 2)
d2.destroy(); dlg.destroy(); app.destroy()
print("\nDONE:", "ALL OK" if not FAIL else "FAILURES: %s" % FAIL)
sys.exit(1 if FAIL else 0)
