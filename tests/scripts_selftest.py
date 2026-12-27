"""The launch and install scripts (0.9.10): install.sh / run.sh (bash), install.bat / run.bat (Windows), tools/check_deps.py.

It verifies what can be done without Windows and without the internet: the syntax and shape of the files, the dependency check (versions, a missing package), launching via run.sh
(the list of tracks, arguments, relative paths from another directory, error messages) and - if xvfb-run is available - the start of the graphical window.
The real installation from the internet (a clean Python without libraries) is verified manually: VSA_TEST_INSTALL=/path/to/python_without_numpy python3 tests/scripts_selftest.py
"""
import importlib.util
import os
import shutil
import stat
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
FAILS = []


def check(name, cond, detail=""):
    print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail if (not cond or len(str(detail)) < 80) else ""))
    if not cond:
        FAILS.append(name)


def load_check_deps():
    spec = importlib.util.spec_from_file_location("check_deps", os.path.join(ROOT, "tools", "check_deps.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def run(cmd, cwd=None, env=None, timeout=120):
    e = dict(os.environ)
    e.pop("PYTHON", None)
    e.update(env or {})
    p = subprocess.run(cmd, cwd=cwd, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def copy_app(dst):
    """A copy of the application without tests and samples (the scripts are run from the copy so that no .venv is created in the source tree)."""
    for name in ("vsa", "tools"):
        shutil.copytree(os.path.join(ROOT, name), os.path.join(dst, name), ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("install.sh", "run.sh", "run_mac.command", "install.bat", "run.bat", "requirements.txt", "run_gui.py"):
        shutil.copy2(os.path.join(ROOT, name), os.path.join(dst, name))


def main():
    cd = load_check_deps()
    print("== scripts: files, shape, syntax")
    sh = ["install.sh", "run.sh", "run_mac.command", os.path.join("tools", "common.sh")]
    bat = ["install.bat", "run.bat"]
    for f in sh + bat + [os.path.join("tools", "check_deps.py")]:
        check("exists %s" % f, os.path.isfile(os.path.join(ROOT, f)))
    for f in ("install.sh", "run.sh", "run_mac.command", os.path.join("tools", "check_deps.py")):
        check("%s is executable (x-bit)" % f, bool(os.stat(os.path.join(ROOT, f)).st_mode & stat.S_IXUSR))
    for f in sh:
        raw = open(os.path.join(ROOT, f), "rb").read()
        check("%s: LF line endings (without CR), UTF-8" % f, b"\r" not in raw and raw.decode("utf-8") is not None)
    for f in ("install.sh", "run.sh"):
        raw = open(os.path.join(ROOT, f), encoding="utf-8").read()
        check("%s: shebang bash" % f, raw.startswith("#!/usr/bin/env bash\n"))
        rc, out = run(["bash", "-n", os.path.join(ROOT, f)])
        check("%s: bash -n (syntax)" % f, rc == 0, out)
    for f in ("run_mac.command", os.path.join("tools", "common.sh")):
        rc, out = run(["bash", "-n", os.path.join(ROOT, f)])
        check("%s: bash -n (syntax)" % f, rc == 0, out)
    for f in bat:
        raw = open(os.path.join(ROOT, f), "rb").read()
        check("%s: CRLF line endings, without lone LFs" % f, raw.count(b"\r\n") == raw.count(b"\n") and raw.endswith(b"\r\n"))
        check("%s: ASCII only (without console code page problems)" % f, all(b < 128 for b in raw))
        txt = raw.decode("ascii", "replace").replace("\r\n", "\n").lower()
        labels = {ln.strip()[1:] for ln in txt.split("\n") if ln.startswith(":") and not ln.startswith("::")}
        lines = [ln for ln in txt.split("\n") if not ln.startswith("rem")]
        gotos = {ln.split("goto ", 1)[1].strip().lstrip(":").split()[0] for ln in lines if "goto " in ln} - {"eof"}
        calls = {ln.split("call :", 1)[1].split()[0] for ln in lines if "call :" in ln}
        check("%s: every goto/call has a label" % f, gotos <= labels and calls <= labels, (gotos - labels, calls - labels))
        check("%s: in parenthesised blocks there are no parentheses in echo/rem (they would break the block)" % f, not any(ln.startswith("    echo") and ("(" in ln or ")" in ln) for ln in txt.split("\n")))
    ib, rb = [open(os.path.join(ROOT, f), "rb").read().decode() for f in bat]
    check("install.bat and run.bat both pick Python via py -3 / python / python3 and a venv", all(k in t for t in (ib, rb) for k in ("py -3", "python3", ".venv\\Scripts\\python.exe", "check_deps.py")))
    check("run.bat calls install.bat when libraries are missing and passes the arguments to the program", 'install.bat" nopause' in rb and "-m vsa %*" in rb)

    print("== tools/check_deps.py")
    check("vtuple: '1.24.3rc1' → (1, 24, 3); '2' → (2, 0, 0)", cd.vtuple("1.24.3rc1") == (1, 24, 3) and cd.vtuple("2") == (2, 0, 0))
    check("satisfied: >= a ==", cd.satisfied("1.10.0", ">=", "1.9") and not cd.satisfied("1.8", ">=", "1.9") and cd.satisfied("2.0", "==", "2.0.0") and cd.satisfied("1", "", ""))
    with tempfile.TemporaryDirectory() as t:
        req = os.path.join(t, "req.txt")
        open(req, "w").write("# comment\nnumpy>=1.0\n\npypdf >= 1.0  # after the line\n-r other.txt\n")
        check("parse_requirements: comments, spaces, -r", cd.parse_requirements(req) == [("numpy", ">=", "1.0"), ("pypdf", ">=", "1.0")], cd.parse_requirements(req))
        open(req, "w").write("numpy>=1.0\n")
        check("problems: an installed package in a sufficient version → no problems", cd.problems(req) == [], cd.problems(req))
        open(req, "w").write("numpy>=999\npackage_that_does_not_exist_xyz>=1.0\n")
        pr = cd.problems(req)
        check("problems: a too new version and a missing package are reported", len(pr) == 2 and "needed >=999" in pr[0] and "not installed" in pr[1], pr)
        open(req, "w").write("package_that_does_not_exist_xyz>=1.0\n")
        rc, out = run([sys.executable, os.path.join(ROOT, "tools", "check_deps.py")], env={})
        check("the real requirements.txt is satisfied in this environment (code 0)", rc == 0, out)
        errs, warns = cd.import_problems(req)
        check("import_problems: a non-existent package is an error, not a warning", len(errs) == 1 and "package_that_does_not_exist_xyz" in errs[0], errs)
    rc, out = run([sys.executable, os.path.join(ROOT, "tools", "check_deps.py"), "--pyver"])
    check("--pyver: the current Python is 3.10+ (code 0)", rc == 0 and sys.version_info >= (3, 10), out)
    rc, out = run([sys.executable, os.path.join(ROOT, "tools", "check_deps.py"), "--import"])
    check("--import: the libraries can be loaded (code 0)", rc == 0, out)
    check("requirements.txt contains all the libraries that the code imports (numpy, scipy, matplotlib, soundfile, pypdf)",
          {n for n, _o, _v in cd.parse_requirements()} >= {"numpy", "scipy", "matplotlib", "soundfile", "pypdf"})
    check("sounddevice (the recording module) is in requirements.txt and is optional: its failure on import only warns",
          "sounddevice" in {n for n, _o, _v in cd.parse_requirements()} and "sounddevice" in cd.OPTIONAL)

    print("== run.sh / install.sh in the copy of the application")
    with tempfile.TemporaryDirectory() as t:
        app = os.path.join(t, "app dir")                   # a space in the path: the scripts must quote correctly
        os.makedirs(app)
        copy_app(app)
        other = os.path.join(t, "elsewhere")
        os.makedirs(other)
        py = sys.executable
        rc, out = run([os.path.join(app, "run.sh"), "list"], cwd=other, env={"PYTHON": py})
        check("run.sh list from another directory and paths with a space: the list of LPs and tracks, code 0", rc == 0 and "Analogue Productions" in out and "--track 9" in out, out[-300:])
        check("run.sh created no .venv or anything else when the libraries are in the system", not os.path.exists(os.path.join(app, ".venv")))
        rc, out = run([os.path.join(app, "install.sh")], cwd=other, env={"PYTHON": py})
        check("install.sh: if everything is there, it installs nothing and ends with code 0", rc == 0 and "nothing to install" in out and "Done" in out and not os.path.exists(os.path.join(app, ".venv")), out[-300:])
        rc, out = run([os.path.join(app, "run.sh"), "list"], cwd=other, env={"PYTHON": "/nonexistent/python"})
        check("run.sh with a wrong PYTHON: an understandable error, code 1", rc == 1 and "is not Python 3.10" in out and "Python 3.10 or newer was not found" in out, out[-300:])
        rc, out = run(["bash", os.path.join(app, "run_mac.command"), "list"], cwd=other, env={"PYTHON": py})
        check("run_mac.command hands over the launch to run.sh (also with parameters)", rc == 0 and "Analogue Productions" in out, out[-200:])
        # a relative path to a file applies from the place of launch, not from the application folder
        rc, out = run([os.path.join(app, "run.sh"), "analyze", "--lp", "ap", "--track", "9", "nonexistent.wav"], cwd=other, env={"PYTHON": py})
        check("a relative path to a WAV is taken from the current directory (the error speaks of a non-existent file, not of the application folder)", rc != 0 and "app dir" not in out.split("nonexistent.wav")[0][-200:], out[-300:])
        if shutil.which("xvfb-run"):
            rc, out = run(["xvfb-run", "-a", "timeout", "12", os.path.join(app, "run.sh")], cwd=other, env={"PYTHON": py, "VSA_CONFIG_DIR": os.path.join(t, "cfg")}, timeout=60)
            check("run.sh without parameters: the graphical window starts and runs (timeout 124, not a crash)", rc == 124, "code %d: %s" % (rc, out[-300:]))
        else:
            print("   (xvfb-run is not available - the start of the window is not verified)")

    real = os.environ.get("VSA_TEST_INSTALL")
    if real:
        print("== a real installation into a clean Python (%s) - needs the internet" % real)
        with tempfile.TemporaryDirectory() as t:
            app = os.path.join(t, "app")
            os.makedirs(app)
            copy_app(app)
            rc, out = run([os.path.join(app, "install.sh")], env={"PYTHON": real}, timeout=900)
            check("install.sh: creates .venv, installs the libraries and verifies the import (code 0)", rc == 0 and os.path.isfile(os.path.join(app, ".venv", "bin", "python")) and "Done" in out, out[-500:])
            rc, out = run([os.path.join(app, ".venv", "bin", "python"), os.path.join(app, "tools", "check_deps.py")])
            check("after the installation the dependency check in .venv is fine", rc == 0, out)
            rc, out = run([os.path.join(app, "install.sh")], env={"PYTHON": real})
            check("a repeated installation does nothing", rc == 0 and "nothing to install" in out, out[-300:])
            rc, out = run([os.path.join(app, ".venv", "bin", "python"), "-m", "pip", "uninstall", "-y", "pypdf"])
            rc, out = run([os.path.join(app, "run.sh"), "list"], timeout=900)
            check("run.sh after removing a package starts the installation by itself and then the application", rc == 0 and "starting the installation" in out and "Analogue Productions" in out, out[-400:])

    print()
    if FAILS:
        print("FAILURES (%d): %s" % (len(FAILS), "; ".join(FAILS)))
        return 1
    print("DONE: ALL OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
