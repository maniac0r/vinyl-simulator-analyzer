"""GUI test of the track check dialog: dragging the edges with the mouse, a right click (menu), splitting, a new range by dragging.

Requires tkinter and a display (Linux without a display: xvfb-run -a python tests/gui_review_mouse.py). It uses a small real debug detection file.
"""
import os, sys, tempfile
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault('VSA_CONFIG_DIR', tempfile.mkdtemp(prefix="vsa_cfg_"))
import tkinter as tk
from tkinter import ttk
from vsa import theme, sides
from vsa.reviewgui import ReviewDialog
meta, sc = sides.load_detection_dump(os.path.join(ROOT, 'tests', 'data', 'ap_both_sides_real_detection.npz'))
segs, info = sides.segment_frames(sc)
matches, G, notes = sides._match_side(segs, sc, "ap", meta["sides"], meta["speed"])
sides.compute_cuts(matches, segs, sc)
det = dict(scan=sc, segments=segs, matches=matches, info=info, notes=[], sides_used=list(meta["sides"]))
FAIL = []
def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail)
    if not cond: FAIL.append(name)
root = tk.Tk(); root.geometry("200x100+0+0")
root.pal = theme.palette(False)
st = ttk.Style(root); st.configure("Dim.TLabel", foreground=root.pal["dim"])
dlg = ReviewDialog(root, 'ap_both.wav', meta["fs"], meta["nframes"], det, list(meta["sides"]), 'ap')
menus = []
_orig_popup = tk.Menu.tk_popup
def fake_popup(self, x, y, entry=""):
    n = self.index("end")
    menus.append([(self.entrycget(i, "label"), self.entrycget(i, "state")) for i in range(n + 1) if self.type(i) == "command"])
tk.Menu.tk_popup = fake_popup
def idx_of(no):
    return [i for i, r in enumerate(dlg.model.rows) if r.orig.ex["no"] == no][0]
def ev(kind, x, y=100, **kw):
    dlg.cv.event_generate(kind, x=x, y=y, **kw); dlg.update()
def step():
    try:
        step_()
    except Exception:
        import traceback; traceback.print_exc()
        FAIL.append('exception')
        root.destroy()

def step_():
    m = dlg.model
    i = idx_of(12)
    dlg.tt.selection_set("r%d" % i); dlg.update()
    check("the selected row", dlg.sel_row == i)
    r = m.rows[i]
    t0, t1 = r.t0, r.t1
    dlg._set_view(t0 - 40, t1 + 40); dlg.update()
    w = max(dlg.cv.winfo_width(), 200)
    xa, xb = dlg._x(t0, w), dlg._x(t1, w)
    print("box", t0, t1, "x", xa, xb, "w", w)
    # cursor at the edge
    ev("<Motion>", int(xa) + 2)
    check("cursor at the edge", dlg.cv.cget("cursor") == "sb_h_double_arrow", dlg.cv.cget("cursor"))
    ev("<Motion>", int(0.5 * (xa + xb)))
    check("the cursor in the middle without a change", dlg.cv.cget("cursor") == "", repr(dlg.cv.cget("cursor")))
    # dragging the left edge 60 px to the right
    ev("<ButtonPress-1>", int(xa))
    ev("<B1-Motion>", int(xa) + 30); ev("<B1-Motion>", int(xa) + 60)
    check("during dragging the model does not change", abs(m.rows[i].t0 - t0) < 1e-9 and not m.rows[i].manual)
    ev("<ButtonRelease-1>", int(xa) + 60)
    t_new = dlg._t(int(xa) + 60)
    check("after release: the start is moved", abs(m.rows[i].t0 - t_new) < 0.2 and m.rows[i].manual and abs(m.rows[i].t1 - t1) < 1e-6,
          "%.2f -> %.2f (expected %.2f)" % (t0, m.rows[i].t0, t_new))
    check("the table is updated", dlg.tt.set("r%d" % i, "start") != "")
    # dragging the right edge to the left
    r = m.rows[i]; xb = dlg._x(r.t1, w)
    ev("<ButtonPress-1>", int(xb)); ev("<B1-Motion>", int(xb) - 50); ev("<ButtonRelease-1>", int(xb) - 50)
    check("the end is moved to the left", m.rows[i].t1 < t1 - 1.0, "%.2f -> %.2f" % (t1, m.rows[i].t1))
    # dragging beyond the other edge is clipped
    r = m.rows[i]; xa2 = dlg._x(r.t0, w)
    ev("<ButtonPress-1>", int(xa2)); ev("<B1-Motion>", int(xa2) + 4000); ev("<ButtonRelease-1>", int(xa2) + 4000)
    check("the edge does not exceed the other one (the minimum length)", m.rows[i].t1 - m.rows[i].t0 >= m.MIN_TRACK_S - 1e-6, "%.2f-%.2f" % (m.rows[i].t0, m.rows[i].t1))
    # a click without dragging changes nothing
    before = (m.rows[i].t0, m.rows[i].t1)
    ev("<ButtonPress-1>", int(dlg._x(m.rows[i].t0, w)) + 1); ev("<ButtonRelease-1>", int(dlg._x(m.rows[i].t0, w)) + 1)
    check("a click on an edge without a movement changes nothing", before == (m.rows[i].t0, m.rows[i].t1))
    # right click: the menu
    m.reset(); dlg._fill_trees(); dlg._on_row()
    i12, i13 = idx_of(12), idx_of(13)
    s12 = m.rows[i12].seg
    mid = 0.5 * (s12.a + s12.b) * sides.FRAME_S
    dlg._set_view(mid - 120, mid + 120); dlg.update()
    xm = dlg._x(mid, max(dlg.cv.winfo_width(), 200))
    menus.clear()
    ev("<Button-3>", int(xm), rootx=int(xm), rooty=100)
    print(menus)
    check("the menu opened with the item Split here", bool(menus) and any(l.startswith("Split here") for l, _ in menus[0]), str(menus[:1]))
    check("a right click selects the track under the cursor", dlg.sel_row == i12)
    # splitting via the menu (calling the action): the left part -> track 12, the right -> 13 (if unassigned)
    m.clear(i13); dlg._fill_trees()
    n0 = len(m.segments)
    dlg._do_split(("seg", s12), mid)
    check("splitting: one more section", len(m.segments) == n0 + 1)
    check("splitting: both 12 and 13 assigned", m.rows[i12].seg is not None and m.rows[i13].seg is not None and m.rows[i12].seg is not m.rows[i13].seg)
    check("splitting: 12 to the left of 13", m.rows[i12].t1 <= m.rows[i13].t0 + 8.0 and m.rows[i12].t0 < m.rows[i13].t0,
          "%.1f-%.1f / %.1f-%.1f" % (m.rows[i12].t0, m.rows[i12].t1, m.rows[i13].t0, m.rows[i13].t1))
    # a new range by dragging for an unassigned track
    m.clear(i13); dlg._fill_trees(); dlg.tt.selection_set("r%d" % i13); dlg.update()
    dlg._set_view(0, dlg.T); dlg.update()
    w = max(dlg.cv.winfo_width(), 200)
    ta, tb = 900.0, 960.0
    xa3, xb3 = int(dlg._x(ta, w)), int(dlg._x(tb, w))
    ev("<ButtonPress-1>", xa3); ev("<B1-Motion>", xa3 + 20); ev("<B1-Motion>", xb3); ev("<ButtonRelease-1>", xb3)
    check("dragging in the graph creates the range of an unassigned track", m.rows[i13].seg is not None and m.rows[i13].manual and abs(m.rows[i13].t0 - ta) < 8, "%.1f-%.1f" % (m.rows[i13].t0, m.rows[i13].t1))
    # splitting a manual range
    tmid = 0.5 * (m.rows[i13].t0 + m.rows[i13].t1)
    nxt = [k for k in range(len(m.rows)) if m.rows[k].orig.side == m.rows[i13].orig.side and k > i13 and m.rows[k].seg is None]
    dlg._do_split(("row", i13), tmid)
    check("splitting a manual range: the left part stays", abs(m.rows[i13].t1 - tmid) < 0.1)
    # re-edit state
    check("to_state is JSON-compatible", __import__("json").dumps(m.to_state()) is not None)
    dlg.destroy(); root.destroy()
dlg.after(800, step)
root.mainloop()
print("\n" + ("GUI MOUSE: ALL OK" if not FAIL else "FAILED: " + ", ".join(FAIL)))
sys.exit(1 if FAIL else 0)
