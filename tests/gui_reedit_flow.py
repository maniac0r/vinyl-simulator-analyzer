"""GUI test of the main window: the analysis of a side -> “Edit the tracks of the last analysis…” -> editing with the mouse in the dialog -> recalculation of only the changed
tracks; without a change; a selection from several analyses. Requires tkinter, a display (Linux: xvfb-run -a python tests/gui_reedit_flow.py), pypdf.
Takes ~1.5 min (a synthetic recording of side A of the test LP is generated into a temporary directory).
"""
import os, sys, tempfile, time
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.environ.setdefault('VSA_CONFIG_DIR', tempfile.mkdtemp(prefix="vsa_cfg_"))
import tkinter as tk
from tkinter import filedialog, messagebox
import vsa.gui as G
from vsa.gui import App
from vsa.reviewgui import ReviewDialog
FAIL = []
def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond: FAIL.append(name)
import make_test_wavs as gen
from vsa.wavio import write_wav24
WAV = os.path.join(tempfile.mkdtemp(prefix="vsa_gui_"), "side_ap_A.wav")
_x, _t = gen.make_side("ap", "A", 96000)
write_wav24(WAV, _x, 96000)
filedialog.askopenfilename = lambda *a, **k: WAV
infos = []
messagebox.showinfo = lambda *a, **k: infos.append(a)
messagebox.showerror = lambda *a, **k: infos.append(("ERR",) + a)
app = App()
app.auto_open.set(False)
G.open_path = lambda p: True
state = {"phase": 0, "t0": time.time()}
def find_dlg():
    for w in app.winfo_children():
        if isinstance(w, ReviewDialog):
            return w
def wait_done(next_phase):
    d = find_dlg()
    if d is not None:
        state["dlg"] = d
        handler = state.get("on_dlg")
        if handler:
            state["on_dlg"] = None
            handler(d)
    if not app.busy and state.get("started") and not d:
        state["phase"] = next_phase
        state["started"] = False
        app.after(200, drive)
        return
    app.after(300, lambda: wait_done(next_phase))
def drive():
    ph = state["phase"]
    if time.time() - state["t0"] > 300:
        FAIL.append("timeout"); app.destroy(); return
    if ph == 0:
        app.tree.selection_set([k for k, v in app.nodes.items() if v[0] == "side" and v[2] == "A"][0]); app.update()
        check("before the analysis the edit button is disabled", "disabled" in app.btn_reedit.state(), str(app.btn_reedit.state()))
        check("the choice of the number of processes: Auto by default", app.workers_var.get() == "Auto" and app._workers() is None, app.workers_var.get())
        app.workers_var.set("2")
        check("the choice of the number of processes: 2", app._workers() == 2)
        state["on_dlg"] = lambda d: (check("the first check is not a reedit", not d.reedit), d.accept())
        app.start_side("A"); state["started"] = True
        wait_done(1)
    elif ph == 1:
        txt = app.txt.get("1.0", "end")
        check("the first analysis finished, PDF", bool(app.last_pdf) and os.path.exists(app.last_pdf), app.last_pdf)
        check("a hint about editing in the text", "Edit the tracks of the last analysis" in txt)
        check("the edit button is enabled", "disabled" not in app.btn_reedit.state(), str(app.btn_reedit.state()))
        check("description of the last analysis", "side_ap_A.wav" in app.lbl_reedit.cget("text"), app.lbl_reedit.cget("text"))
        state["pdf1"] = app.last_pdf
        def on_dlg(d):
            check("the second check is a reedit", d.reedit)
            m = d.model
            i = [k for k, r in enumerate(m.rows) if r.orig.ex["no"] == 3][0]
            check("at the start nothing to recalculate", d.n_dirty == 0)
            d.tt.selection_set("r%d" % i); d.update()
            d._set_view(m.rows[i].t0 - 30, m.rows[i].t1 + 30); d.update()
            w = max(d.cv.winfo_width(), 200)
            xa = int(d._x(m.rows[i].t0, w))
            for kind, x in (("<ButtonPress-1>", xa), ("<B1-Motion>", xa + 25), ("<B1-Motion>", xa + 50), ("<ButtonRelease-1>", xa + 50)):
                d.cv.event_generate(kind, x=x, y=100); d.update()
            check("the start of track 3 changed with the mouse", m.rows[i].manual)
            check("the column Analysis: it will be recalculated", d.n_dirty >= 1 and d.tt.set("r%d" % i, "calc") == "will be recalculated", str(d.tt.set("r%d" % i)))
            d.accept()
        state["on_dlg"] = on_dlg
        app.start_reedit(); state["started"] = True
        wait_done(2)
    elif ph == 2:
        txt = app.txt.get("1.0", "end")
        check("the second analysis: a new PDF", app.last_pdf != state["pdf1"] and os.path.exists(app.last_pdf), app.last_pdf)
        check("a message about the recalculated tracks", "recalculated tracks" in txt, txt[:300])
        # without a change
        def on_dlg(d):
            d.accept()   # showinfo (patched) -> the dialog stays; we cancel
            check("without a change: the dialog warns", any("No change" in str(i) for i in infos), str(infos[-1:]))
            d.cancel()
        state["on_dlg"] = on_dlg
        def click_picker():
            ps = [w for w in app.winfo_children() if isinstance(w, G.SessionPicker)]
            check("a selection from two analyses was displayed", len(ps) == 1 and len(ps[0].tv.get_children()) == 2, str(len(ps)))
            if ps: ps[0].ok()
        app.after(700, click_picker)
        app.start_reedit(); state["started"] = True
        wait_done(3)
    elif ph == 3:
        check("cancelling the dialog: the status “The analysis was cancelled”", "cancelled" in app.status.get(), app.status.get())
        from vsa import session
        ss = session.list_sessions("ap")
        check("there are two analyses in the list of sessions", len(ss) == 2, str(len(ss)))
        app.destroy()
app.after(800, drive)
app.mainloop()
print("\n" + ("GUI FLOW: ALL OK" if not FAIL else "FAILED: " + ", ".join(FAIL)))
sys.exit(1 if FAIL else 0)
