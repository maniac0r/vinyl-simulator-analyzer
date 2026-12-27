"""Setup: mat, puck and rack (0.10.1) - saving, the label in the report, backward compatibility of the old setup.json."""
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

fails = []
def check(name, ok, extra=""):
    print(("ok   " if ok else "FAIL ") + name + ((" - " + str(extra)) if extra and not ok else ""))
    if not ok:
        fails.append(name)

d = tempfile.mkdtemp()
os.environ["VSA_CONFIG_DIR"] = d
from vsa import model as M
from vsa.model import Setup, load_setup, save_setup

s = Setup()
check("default: no mat, puck or rack", s.mat_name == "" and s.mat_mm == 0.0 and s.puck_g == 0.0 and s.rack_name == "" and s.accessory_label() == "")
s.mat_name, s.mat_mm, s.puck_name, s.puck_g, s.rack_name = "Hexmat Eclipse", 3.0, "Pro-Ject Record Puck", 300.0, "IsoHertz T1"
lab = s.accessory_label()
check("the label contains the mat with its thickness, the puck with its mass and the rack",
      "mat Hexmat Eclipse 3 mm" in lab and "puck Pro-Ject Record Puck 300 g" in lab and "stand IsoHertz T1" in lab, lab)
save_setup(s)
raw = json.loads((Path(d) / "setup.json").read_text(encoding="utf-8"))
check("setup.json has the fields for sim3d", raw["mat_mm"] == 3.0 and raw["mat_name"] == "Hexmat Eclipse" and raw["puck_g"] == 300.0 and raw["rack_name"] == "IsoHertz T1")
s2 = load_setup()
check("loading returns the same values", (s2.mat_name, s2.mat_mm, s2.puck_name, s2.puck_g, s2.rack_name) == (s.mat_name, s.mat_mm, s.puck_name, s.puck_g, s.rack_name))
# an old setup.json without the new fields
(Path(d) / "setup.json").write_text(json.dumps({"rpm": 45.0, "arm_name": "X"}), encoding="utf-8")
s3 = load_setup()
check("an old setup.json without the new fields loads with the default values", s3.rpm == 45.0 and s3.mat_mm == 0.0 and s3.accessory_label() == "")
only = Setup(mat_mm=2.0)
check("thickness only: a label without a name", only.accessory_label() == "mat 2 mm", only.accessory_label())
only = Setup(rack_name="Ground it E")
check("rack only", only.accessory_label() == "stand Ground it E", only.accessory_label())

# the dialog contains the new fields (without opening the window)
src = (Path(__file__).resolve().parents[1] / "vsa" / "gui.py").read_text(encoding="utf-8")
check("the Setup dialog has all five new fields", all('("%s"' % k in src for k in ("mat_name", "mat_mm", "puck_name", "puck_g", "rack_name")))
# the report and the summary use the label
for f in ("report.py", "summary.py"):
    t = (Path(__file__).resolve().parents[1] / "vsa" / f).read_text(encoding="utf-8")
    check("%s writes the label of the mat/puck/rack" % f, "accessory_label" in t)

print("\nRESULT:", "ALL OK" if not fails else "%d FAILURES" % len(fails))
sys.exit(1 if fails else 0)
