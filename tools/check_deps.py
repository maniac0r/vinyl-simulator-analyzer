#!/usr/bin/env python3
"""Dependency check of Vinyl Setup Analyzer (for the scripts install.sh / run.sh / install.bat / run.bat).

  python tools/check_deps.py            finds out whether the libraries from requirements.txt are installed in a sufficient version (without importing, fast);
                                        0 = yes, 1 = no (prints what is missing or old)
  python tools/check_deps.py --import   in addition really imports the libraries (catches e.g. a missing system libsndfile) and checks tkinter
                                        (its absence is only a warning: the graphical interface will not work, the command line will); 0 = OK
  python tools/check_deps.py --pyver    0 if Python is 3.10 or newer (otherwise 1)

The file must be runnable even on an old Python 3 (so that it can write “Python is too old”), hence the simple syntax and imports only inside functions.
"""
import os
import re
import sys

MIN_PYTHON = (3, 10)
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REQUIREMENTS = os.path.join(ROOT, "requirements.txt")
MODULE = {}                                  # package name → module name, if they differ (in this project they do not)
IMPORT_HINT = {
    "soundfile": "On Linux: sudo apt install libsndfile1 (Debian/Ubuntu); on macOS: brew install libsndfile.",
    "sounddevice": "On Linux: sudo apt install libportaudio2 (Debian/Ubuntu); macOS and Windows have PortAudio in the package.",
}
OPTIONAL = ("sounddevice",)                  # optional: a missing one only warns (the recording module will not work), it does not block starting
TK_HINT = ("Linux (Debian/Ubuntu): sudo apt install python3-tk · macOS (Homebrew): brew install python-tk, or Python from python.org · "
           "Windows: in the Python installer turn on “tcl/tk and IDLE” (Modify).")


def say(text):
    """print that does not crash on a console with an encoding without special characters (Windows when the output is redirected)."""
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.encode("ascii", "replace").decode("ascii"))


def vtuple(s):
    """'1.24.3rc1' → (1, 24, 3): the first three numbers of the version (for comparison; pre-releases are not handled)."""
    nums = [int(x) for x in re.findall(r"\d+", str(s))[:3]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def parse_requirements(path=REQUIREMENTS):
    """[(name, operator or '', version or '')] from requirements.txt (comments and empty lines are skipped)."""
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if not line or line.startswith("-"):
                continue
            m = re.match(r"^([A-Za-z0-9_.\-]+)\s*(>=|==|<=|~=|>|<)?\s*([0-9][^\s;,]*)?", line)
            if m:
                out.append((m.group(1), m.group(2) or "", m.group(3) or ""))
    return out


def installed_version(name):
    """The installed version of a package or None (without importing the package)."""
    try:
        from importlib import metadata
    except ImportError:                                  # Python < 3.8: unsupported, but it must not crash
        return None
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def satisfied(have, op, want):
    if not op or not want:
        return True
    a, b = vtuple(have), vtuple(want)
    if op == ">=":
        return a >= b
    if op == "==":
        return a == b
    if op == ">":
        return a > b
    if op == "<=":
        return a <= b
    if op == "<":
        return a < b
    return True                                          # ~= and the others: we do not judge, pip will manage


def problems(path=REQUIREMENTS):
    """A list of descriptions of missing or outdated libraries (empty = all is fine)."""
    out = []
    for name, op, want in parse_requirements(path):
        have = installed_version(name)
        if have is None:
            out.append("%s: not installed (needed %s%s)" % (name, op, want))
        elif not satisfied(have, op, want):
            out.append("%s: installed version %s, needed %s%s" % (name, have, op, want))
    return out


def import_problems(path=REQUIREMENTS):
    """(errors, warnings) after really importing the libraries and tkinter."""
    import importlib
    errs, warns = [], []
    for name, _op, _want in parse_requirements(path):
        mod = MODULE.get(name, name.replace("-", "_"))
        try:
            importlib.import_module(mod)
        except Exception as e:                           # also an OSError from a missing system library
            hint = IMPORT_HINT.get(name, "")
            if name in OPTIONAL:
                warns.append("optional library %s did not load (%s): the recording module will not work, the rest will. %s" % (mod, e, hint))
            else:
                errs.append("import %s failed: %s %s" % (mod, e, hint))
    try:
        importlib.import_module("tkinter")
    except Exception as e:
        warns.append("tkinter is missing (%s): the graphical interface will not work, the command line (list, analyze, side …) will. %s" % (e, TK_HINT))
    return errs, warns


def main(argv):
    if "--pyver" in argv:
        return 0 if sys.version_info >= MIN_PYTHON else 1
    if sys.version_info < MIN_PYTHON:
        say("Python %d.%d is too old, %d.%d or newer is needed." % (sys.version_info[0], sys.version_info[1], MIN_PYTHON[0], MIN_PYTHON[1]))
        return 1
    pr = problems()
    for p in pr:
        say("  - " + p)
    if pr:
        return 1
    if "--import" in argv:
        errs, warns = import_problems()
        for w in warns:
            say("WARNING: " + w)
        for e in errs:
            say("ERROR: " + e)
        return 1 if errs else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
