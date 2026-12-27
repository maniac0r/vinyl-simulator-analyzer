"""GUI test: the “Compare measurements” window also offers both sides of the AP Test LP together (A+B) - the default selection, the number of tracks, the track filter, the PDF.
Requires tkinter + a display (xvfb-run -a python3.12 tests/gui_compare_sides.py)."""
import os, sys, tempfile
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
CFG = tempfile.mkdtemp(prefix="vsa_cfg_")
os.environ['VSA_CONFIG_DIR'] = CFG
from vsa import history
from vsa.gui import App, CompareDialog
import vsa.gui as G
FAIL = []
def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond: FAIL.append(name)

def side(day, h, m0, nos, f, sd, v):
    return [{"ts": "%s %02d:%02d:00" % (day, h, m0 + i), "lp": "ap", "track": "ap:%d" % no, "file": "/x/" + f, "key": {"thd_pct": v, "xtalk_db": -20.0 - v * 10},
             "side": sd, "stretch": 1.0, "note": "", "ver": "0.8.0"} for i, no in enumerate(nos)]
recs = (side("2026-11-25", 20, 0, range(1, 11), "A1.flac", "side A (1)", 0.30) + side("2026-11-25", 20, 30, range(11, 17), "B1.flac", "side B (2)", 0.30) +
        side("2026-11-26", 19, 0, range(1, 11), "A2.flac", "side A (1)", 0.10) + side("2026-11-26", 19, 30, range(11, 17), "B2.flac", "side B (2)", 0.10))
history.append_records(recs)
app = App(); app.update()
dlg = CompareDialog(app); dlg.update()
labs = list(dlg.cb_b.cget("values"))
check("the selection contains both sides together and also the individual sides", sum("both sides" in l for l in labs) == 2 and sum("both sides" not in l for l in labs) == 4, str(labs))
check("by default: B = the newest measurement of both sides", "both sides" in dlg.cb_b.get() and "2026-11-26" in dlg.cb_b.get(), dlg.cb_b.get())
check("by default: A = the older measurement of both sides (not its own side)", "both sides" in dlg.cb_a.get() and "2026-11-25" in dlg.cb_a.get(), dlg.cb_a.get())
check("the comparison contains all 16 tracks (both side A and B)", len(dlg.blocks) == 16, str(len(dlg.blocks)))
check("the overall improvement is displayed", "Common tracks: 16" in dlg.lbl.get(), dlg.lbl.get())
# an individual side B against an individual side B
for i, l in enumerate(labs):
    if "both sides" not in l and "B2.flac" in l:
        dlg.cb_b.current(i)
    if "both sides" not in l and "B1.flac" in l:
        dlg.cb_a.current(i)
dlg._show(); dlg.update()
check("side B against side B: 6 tracks", len(dlg.blocks) == 6, str(len(dlg.blocks)))
# a filter on a track of side A: the merged measurements stay (they contain it)
for name in dlg.trk_names:
    if dlg.trk_names[name] == 3:
        dlg.trk_var.set(name)
dlg._on_track(); dlg.update()
l3 = list(dlg.cb_b.cget("values"))
check("filter of track 3: sides A and the merged measurements are offered, without sides B", len(l3) == 4 and not any("B2.flac" in l and "both" not in l for l in l3), str(l3))
check("filter of track 3: the comparison has one track", len(dlg.blocks) == 1, str(len(dlg.blocks)))
# PDF of merged measurements
dlg.trk_var.set(dlg.ALL); dlg._on_track(); dlg.update()
out = os.path.join(CFG, "both.pdf")
G.filedialog.asksaveasfilename = lambda **k: out
dlg.save_pdf(); dlg.update()
check("the PDF from the comparison of both sides was created", os.path.exists(out) and os.path.getsize(out) > 4000)
try:
    import pypdf
    tx = " ".join(p.extract_text() for p in pypdf.PdfReader(out).pages)
    check("the PDF lists both sides and both files", "both sides" in tx and "A2.flac + B2.flac" in tx, tx[:100])
except ImportError:
    pass
dlg.destroy(); app.destroy()
print()
print("DONE" if not FAIL else "FAILURES: %s" % FAIL)
sys.exit(1 if FAIL else 0)
