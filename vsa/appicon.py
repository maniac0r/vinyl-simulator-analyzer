"""The application icon in the window, on the taskbar and in the Dock - instead of the default Python icon (the rocket on macOS, the Python logo elsewhere).

When started via run.sh / run.bat the application runs in the Python interpreter, so the system assigns it the Python icon without any intervention.
That is why we set it at run time:
  * all systems: Tk `iconphoto` (windows including dialogs),
  * Windows: own AppUserModelID (otherwise the taskbar groups the window under python.exe with its icon) + `iconbitmap` with an .ico,
  * macOS: the Dock icon via NSApplication.setApplicationIconImage (Tk sometimes does not set it by itself).
Every step is in try/except - a missing icon or an unknown version of the system must not bring the application down.
"""
from .i18n import tl
import os
import sys

APP_ID = "Maniac.VinylSetupAnalyzer"


def asset(name):
    """Path to the icon file (also in a frozen PyInstaller application) or None."""
    here = os.path.dirname(os.path.abspath(__file__))
    bases = [os.path.join(here, "assets")]
    if getattr(sys, "_MEIPASS", None):
        bases.append(os.path.join(sys._MEIPASS, "vsa", "assets"))
    for b in bases:
        p = os.path.join(b, name)
        if os.path.isfile(p):
            return p
    return None


def prepare_process():
    """Before the Tk window is created: Windows - own application identity, so that the taskbar uses the window icon, not python.exe."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass


def _mac_dock(png):
    """macOS: [[NSApplication sharedApplication] setApplicationIconImage:[[NSImage alloc] initWithContentsOfFile:path]]."""
    import ctypes
    import ctypes.util
    objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc") or "/usr/lib/libobjc.A.dylib")
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    sig0 = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    sig1 = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    send0 = sig0(("objc_msgSend", objc))
    send1 = sig1(("objc_msgSend", objc))
    cls = lambda n: objc.objc_getClass(n)          # noqa: E731
    sel = lambda n: objc.sel_registerName(n)       # noqa: E731
    ns_string = send1(cls(b"NSString"), sel(b"stringWithUTF8String:"), ctypes.cast(ctypes.c_char_p(png.encode("utf-8")), ctypes.c_void_p))
    image = send1(send0(cls(b"NSImage"), sel(b"alloc")), sel(b"initWithContentsOfFile:"), ns_string)
    if image:
        send1(send0(cls(b"NSApplication"), sel(b"sharedApplication")), sel(b"setApplicationIconImage:"), image)


def apply(root):
    """After the Tk root window has been created. Returns True if the icon was set at least in the window."""
    png = asset("icon.png")
    if png is None:
        return False
    done = False
    try:
        import tkinter as tk
        img = tk.PhotoImage(master=root, file=png)
        root.iconphoto(True, img)            # True = also for all further windows (dialogs, reports)
        root._vsa_icon = img                 # Tk keeps only a weak reference - the image must not be deleted
        done = True
    except Exception:
        pass
    if sys.platform == "win32":
        ico = asset("icon.ico")
        if ico:
            try:
                root.iconbitmap(default=ico)
                done = True
            except Exception:
                pass
    elif sys.platform == "darwin":
        try:
            _mac_dock(png)
            done = True
        except Exception:
            pass
    return done
