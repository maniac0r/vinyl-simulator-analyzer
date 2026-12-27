"""Application icon: the files are valid, the window gets it and a missing icon does not bring the application down.
Requires tkinter + a display (Linux: xvfb-run -a python3.12 tests/appicon_selftest.py)."""
import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vsa import appicon  # noqa: E402


def main():
    png, ico = appicon.asset("icon.png"), appicon.asset("icon.ico")
    assert png and ico, "the icon files are missing in vsa/assets"
    with open(png, "rb") as f:
        head = f.read(24)
    assert head[:8] == b"\x89PNG\r\n\x1a\n", "icon.png is not a PNG"
    w, h = int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
    assert w == h and w >= 256, "the icon should be square, at least 256 px, it is %dx%d" % (w, h)
    with open(ico, "rb") as f:
        d = f.read(6)
    assert d[:4] == b"\x00\x00\x01\x00" and int.from_bytes(d[4:6], "little") >= 4, "icon.ico is not an ICO with several sizes"

    appicon.prepare_process()
    root = tk.Tk()
    try:
        assert appicon.apply(root) is True
        img = root._vsa_icon
        assert img.width() == w and img.height() == h
        root.update()
        # other windows inherit the icon (iconphoto default=True) and nothing crashes
        top = tk.Toplevel(root)
        top.update()
        top.destroy()
    finally:
        root.destroy()

    # a missing icon file: nothing crashes
    orig = appicon.asset
    appicon.asset = lambda name: None
    try:
        root = tk.Tk()
        assert appicon.apply(root) is False
        root.destroy()
    finally:
        appicon.asset = orig
    print("appicon OK (%dx%d, platform %s)" % (w, h, sys.platform))


if __name__ == "__main__":
    main()
