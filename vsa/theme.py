"""Light/dark mode: detecting the OS setting (macOS, Windows, GNOME/KDE) and a colour palette for Tk widgets."""
from .i18n import tl
import os
import subprocess
import sys

LIGHT = dict(bg="#ffffff", fg="#1d1d1f", dim="#6e6e73", sel_bg="#b3d7ff", sel_fg="#000000",
             ok="#2a9d57", warn="#c27400", bad="#d1342f", info="#1f6fbf", extra="#b25e00",
             win="#ececec", field="#ffffff", button="#e1e1e1", border="#b0b0b0")
DARK = dict(bg="#1e1e1e", fg="#e8e8e8", dim="#9a9a9f", sel_bg="#3a5f8f", sel_fg="#ffffff",
            ok="#5fd08c", warn="#f5a623", bad="#ff6b63", info="#6db3f2", extra="#ffb454",
            win="#2b2b2b", field="#1e1e1e", button="#3d3d3d", border="#555555")


def _run(cmd, timeout=2.0):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip()
    except Exception:
        return 1, ""


def os_is_dark(root=None):
    """True if the operating system is switched to the dark mode. It is called repeatedly (fast, without side effects)."""
    forced = os.environ.get("VSA_THEME", "").lower()
    if forced in ("dark", "light"):
        return forced == "dark"
    try:
        if sys.platform == "darwin":
            rc, out = _run(["defaults", "read", "-g", "AppleInterfaceStyle"])
            return rc == 0 and "dark" in out.lower()
        if os.name == "nt":
            import winreg           # noqa
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
        rc, out = _run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"])
        if rc == 0 and out:
            return "dark" in out.lower()
        gtk = os.environ.get("GTK_THEME", "")
        if gtk:
            return "dark" in gtk.lower()
    except Exception:
        pass
    return False


def palette(dark):
    return dict(DARK if dark else LIGHT)
