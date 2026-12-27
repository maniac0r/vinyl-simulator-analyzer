"""Vstupný skript (pre PyInstaller a dvojklik)."""
import multiprocessing

from vsa.gui import run_gui

if __name__ == "__main__":
    multiprocessing.freeze_support()      # pracovné procesy paralelnej analýzy (nutné v zamrznutej aplikácii, inde nič nerobí)
    raise SystemExit(run_gui())
