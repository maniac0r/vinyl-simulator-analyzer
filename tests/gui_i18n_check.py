"""GUI check of the language versions: opens the main window and the dialogs (Setup, Compare, Eccentricity, Ideal Test LP, History, Development, Recording module, Help),
goes through all elements (buttons, headings, menus, tabs, table columns, texts) and finds the texts that stayed in English (in a language other than English).
Usage:  VSA_LANG=de xvfb-run -a python tests/gui_i18n_check.py        (without VSA_LANG = en)
Requires tkinter and a display."""
import json
import os
import re
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, ROOT)
os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_")
os.environ["VSA_FAKE_ADC"] = "1"
os.environ.setdefault("VSA_LANG", "en")
os.environ.setdefault("VSA_THEME", "light")
import tkinter as tk                      # noqa: E402
from tkinter import messagebox            # noqa: E402
from tkinter import ttk                   # noqa: E402

messagebox.showinfo = messagebox.showerror = messagebox.showwarning = lambda *a, **k: None
messagebox.askyesno = lambda *a, **k: False
from vsa import history, i18n             # noqa: E402
import vsa.gui as G                       # noqa: E402

LANG = i18n.lang
FAIL = []
# the English source texts of the program (the keys of the Slovak dictionary, which has an entry for every text of the code)
KEYS = {k.strip() for k in json.load(open(os.path.join(ROOT, "vsa", "assets", "lang", "sk.json"), encoding="utf-8")) if "@@" not in k and len(k.strip()) >= 6}
SK_ONLY = "ľťďňĺŕ" + ("" if LANG == "fr" else "ô") + ("" if LANG == "de" else "ä")


def check(name, cond, detail=""):
    print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail))
    if not cond:
        FAIL.append(name)


def texts(w, out, where):
    """Collects the texts of the element `w` and all its descendants."""
    def add(s, kind):
        if isinstance(s, str) and s.strip():
            out.append((where, kind, s))
    for opt in ("text", "label", "title"):
        try:
            add(w.cget(opt), opt)
        except Exception:
            pass
    try:
        if isinstance(w, ttk.Notebook):
            for i in range(w.index("end")):
                add(w.tab(i, "text"), "tab")
        if isinstance(w, ttk.Treeview):
            for c in w["columns"]:
                add(w.heading(c, "text"), "heading")
        if isinstance(w, ttk.Combobox):
            for v in w.cget("values"):
                add(str(v), "combo")
        if isinstance(w, tk.Listbox):
            for v in w.get(0, "end"):
                add(str(v), "list")
        if isinstance(w, tk.Text):
            add(w.get("1.0", "end"), "textbox")
        if isinstance(w, tk.Menu):
            for i in range(w.index("end") + 1 if w.index("end") is not None else 0):
                try:
                    add(w.entrycget(i, "label"), "menu")
                except Exception:
                    pass
    except Exception:
        pass
    for c in w.winfo_children():
        texts(c, out, where)
    try:
        m = w.cget("menu")
        if m:
            texts(w.nametowidget(m), out, where)
    except Exception:
        pass


def offenders(items):
    bad = []
    for where, kind, s in items:
        lines = [x.strip() for x in s.split("\n") if x.strip()]
        for ln in lines:
            core = re.sub(r"\s+", " ", ln)
            if core in KEYS and LANG != "en" and i18n.tl(core) != core:
                bad.append((where, kind, ln[:70], "key"))
            elif any(ch in core for ch in SK_ONLY) and LANG != "sk" and kind != "textbox_user":
                bad.append((where, kind, ln[:70], "characters"))
    return bad


def main():
    from vsa.model import Setup
    recs = []
    for k in range(4):
        recs.append({"ts": "2026-11-2%d 20:00:00" % (k + 1), "lp": "ap", "track": "ap:2", "file": "/x/a%d.flac" % k, "key": {"xtalk_db": -14.0 - k, "azim_deg_abs": 2.4 - 0.5 * k},
                     "side": "side A (1)", "stretch": 1.0, "note": "", "ver": "0.11.0", "metrics": [], "worst": "ok", "primary": ["xtalk_db", "Crosstalk", "dB"]})
    history.append_records(recs)
    app = G.App()
    app.update()
    allt = []
    texts(app, allt, "main window")
    wins = [("Setup", lambda: G.SetupDialog(app)), ("Compare", lambda: G.CompareDialog(app)), ("Eccentricity", lambda: G.EccDialog(app)),
            ("Ideal Test LP", lambda: G.SynthDialog(app)), ("History", lambda: app.open_history()), ("Development", lambda: app.open_evolution()),
            ("Recording module", lambda: app.open_recorder()), ("Help", lambda: app.open_help())]
    for name, fn in wins:
        try:
            before = set(app.winfo_children())
            fn()
            app.update()
            new = [c for c in app.winfo_children() if c not in before] or [c for c in app.winfo_children() if isinstance(c, tk.Toplevel)]
            n0 = len(allt)
            for w in new:
                texts(w, allt, name)
            check("window “%s” opened" % name, len(allt) > n0, "(%d texts)" % (len(allt) - n0))
            for w in new:
                try:
                    w.destroy()
                except Exception:
                    pass
            app.update()
        except Exception as e:
            check("window “%s” opened" % name, False, repr(e)[:120])
    print("   in total %d texts from the interface (language %s)" % (len(allt), LANG))
    bad = offenders(allt)
    seen = set()
    uniq = []
    for b in bad:
        if (b[0], b[2]) not in seen:
            seen.add((b[0], b[2]))
            uniq.append(b)
    check("no text in English is left in the interface", not uniq, "%d" % len(uniq))
    for where, kind, s, why in uniq[:60]:
        print("      [%s/%s/%s] %s" % (where, kind, why, s))
    # change of language: it is saved and the program prepares for a restart
    messagebox.askyesno = lambda *a, **k: True
    target = "hu" if LANG != "hu" else "de"
    try:
        app.change_lang(target)
    except Exception as e:
        check("language change without an error", False, repr(e)[:100])
    cfg = os.path.join(os.environ["VSA_CONFIG_DIR"], "lang.json")
    saved = json.load(open(cfg, encoding="utf-8")).get("lang") if os.path.exists(cfg) else None
    check("change of language: the choice was saved and the program prepares for a restart", saved == target and getattr(app, "_restart", False), "%s" % saved)
    print("DONE - %d failures" % len(FAIL))
    try:
        app.destroy()
    except Exception:
        pass
    sys.exit(1 if FAIL else 0)


main()
