"""GUI test of the 33⅓ / 45 rpm switch in the main window: the default 33⅓, switching saves the setting, the Setup dialog and the switch are in sync,
the description is shown only at 45. Requires tkinter + a display (Linux: xvfb-run -a python3.12 tests/gui_speed_flow.py)."""
import os, sys, tempfile
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ['VSA_CONFIG_DIR'] = tempfile.mkdtemp(prefix="vsa_cfg_")
import tkinter as tk
from vsa.gui import App, SetupDialog
from vsa.model import load_setup
FAIL = []
def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond: FAIL.append(name)
app = App()
app.update()
check("the switch: default 33⅓ (value 33.333, the description hidden)", app.speed_var.get() == "33.333" and app.setup.stretch == 1.0 and not app.lbl_speed.winfo_ismapped())
app.speed_var.set("45"); app._on_speed(); app.update()
check("switching to 45: the setting has 45 rpm and stretch 1.35", app.setup.rpm == 45.0 and abs(app.setup.stretch - 1.35) < 1e-9)
check("switching to 45: saved to disk", load_setup().rpm == 45.0)
check("switching to 45: the description of the conversion is visible", app.lbl_speed.winfo_ismapped() and "×1.35" in app.lbl_speed.cget("text"), app.lbl_speed.cget("text")[:60])
dlg = SetupDialog(app)
app.update()
rpm_var = [v for k, v in dlg.vars.items() if k == "rpm"][0] if hasattr(dlg, "vars") and isinstance(dlg.vars, dict) else None
check("the Setup dialog shows 45", rpm_var is not None and str(rpm_var.get()).startswith("45"), str(rpm_var.get() if rpm_var is not None else None))
rpm_var.set("33.333")
dlg.save(); app.update()
check("after saving in the dialog the switch returns to 33⅓ and the description disappears", app.speed_var.get() == "33.333" and app.setup.rpm == 33.333 and not app.lbl_speed.winfo_ismapped())
check("the saved setting is 33⅓", load_setup().rpm == 33.333)
app.destroy()
print("\nDONE:", "ALL OK" if not FAIL else "FAILURES: %s" % FAIL)
sys.exit(1 if FAIL else 0)
