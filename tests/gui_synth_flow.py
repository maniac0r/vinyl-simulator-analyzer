"""GUI test: Tools → “Generate the ideal Test LP…” - the dialog, generating in a thread, the result in the main window.
Requires tkinter and a display (Linux: xvfb-run -a python tests/gui_synth_flow.py). Takes ~20 s (a low sampling rate, 16 bit)."""
import os
import sys
import tempfile
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))
from tkinter import messagebox   # noqa: E402
import vsa.gui as G              # noqa: E402
from vsa.gui import App, SynthDialog   # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond:
        FAIL.append(name)


infos = []
messagebox.showinfo = lambda *a, **k: infos.append(a)
messagebox.showerror = lambda *a, **k: infos.append(("ERR",) + a)
messagebox.askyesno = lambda *a, **k: True
G.open_path = lambda p: True
OUT = tempfile.mkdtemp(prefix="vsa_synth_gui_")
app = App()
app.auto_open.set(False)
state = {"phase": 0, "t0": time.time()}


def find_dlg():
    for w in app.winfo_children():
        if isinstance(w, SynthDialog):
            return w


def step():
    ph = state["phase"]
    if ph == 0:
        app.open_synth()
        d = find_dlg()
        check("the dialog opened", d is not None)
        check("default 192 kHz", d.fs_var.get().startswith("192000"), d.fs_var.get())
        check("default 24 bit", d.bits_var.get().startswith("24"), d.bits_var.get())
        check("the size estimate is in the text", "MB" in d.lbl_est.cget("text"), d.lbl_est.cget("text")[:80])
        d.vars["ap"].set(False)                 # Ortofon only
        d.fs_var.set("44100 Hz")
        d.bits_var.set("16 bit")
        d.dir_var.set(OUT)
        d._upd()
        check("the estimate for Ortofon only", "Ortofon" in d.lbl_est.cget("text") and "Ultimate" not in d.lbl_est.cget("text"), d.lbl_est.cget("text")[:100])
        d.go()
        check("the dialog closed after starting", find_dlg() is None)
        check("the application is busy", app.busy)
        state["phase"] = 1
    elif ph == 1:
        if not app.busy:
            state["phase"] = 2
    elif ph == 2:
        fl = sorted(os.listdir(OUT))
        print("   files:", fl)
        check("the FLAC was created", any(f.endswith(".flac") and "Ortofon" in f and "16bit" in f and "44.1kHz" in f for f in fl))
        check("a label file was created", any(f.endswith(".txt") for f in fl))
        check("no .part", not any(f.endswith(".part") for f in fl))
        txt = app.txt.get("1.0", "end")
        check("the result in the window", "Created files" in txt and "Ortofon" in txt, txt[:120].replace("\n", " | "))
        check("the folder button is active", "disabled" not in app.btn_dir.state())
        check("no error window", not any(i and i[0] == "ERR" for i in infos), str(infos))
        app.destroy()
        return
    if time.time() - state["t0"] > 240:
        check("timeout", False)
        app.destroy()
        return
    app.after(300, step)


app.after(500, step)
app.mainloop()
print("DONE:", "ALL OK" if not FAIL else "FAILURES: %s" % FAIL)
sys.exit(1 if FAIL else 0)
