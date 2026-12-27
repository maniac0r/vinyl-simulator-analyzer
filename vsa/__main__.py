"""Usage:  python -m vsa            -> graphical interface
              python -m vsa analyze --lp ap --track 10 file.wav --out report.pdf
              python -m vsa side --lp ap --sides A side_A.flac           -> a whole LP side from one file (WAV/FLAC)
              python -m vsa side --lp ap --sides AB both.wav               -> both sides in one file
              python -m vsa side --lp ap --sides AB a.wav b.wav            -> both sides in two files (A, B)
              python -m vsa eccrot --lp ap --track 1 --side A --angles 0 180 before.wav after_rotation.wav   -> eccentricity: LP vs turntable
              python -m vsa synth ap|ortofon|all --out FOLDER [--rate 192000] [--bits 24]   -> ideal Test LP (reference FLAC)
              python -m vsa list     -> list of LPs and tracks
              python -m vsa readme   -> prints the help text (manual)
"""
import argparse
import sys


def _setup(args):
    """Setup from disk; `--rpm` overrides it for this run (45 = a recording made at 45 rpm is evaluated as if at 33⅓)."""
    from .model import load_setup
    st = load_setup()
    r = getattr(args, "rpm", None)
    if r:
        st.rpm = 45.0 if r > 40 else 33.333
    return st


def main(argv=None):
    ap = argparse.ArgumentParser(prog="vsa", description="Vinyl Setup Analyzer")
    sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("analyze", help="analyses a single WAV file and saves a PDF report")
    a.add_argument("wav")
    a.add_argument("--lp", required=True, choices=["ap", "ortofon"])
    a.add_argument("--track", required=True, type=int)
    a.add_argument("--partner", help="supplementary WAV (reference / opposite channel)")
    a.add_argument("--out", help="output PDF (by default next to the WAV)")
    a.add_argument("--note", default="", help="note on the measurement (e.g. the arm height)")
    a.add_argument("--no-history", action="store_true")
    a.add_argument("--rpm", type=float, default=None, help="speed during recording: 33 (33⅓, default according to the setup) or 45 - a recording made at 45 rpm is evaluated “as at 33⅓” (not saved into the setup)")
    sd = sub.add_parser("side", help="analyses a whole LP side (or both sides) from a WAV/FLAC recording and saves a summary PDF report")
    sd.add_argument("files", nargs="+", help="one file (a side or both sides) or two files (A, B)")
    sd.add_argument("--lp", required=True, choices=["ap", "ortofon"])
    sd.add_argument("--sides", required=True, choices=["A", "B", "AB"], help="which sides the recording contains")
    sd.add_argument("--out", help="output PDF (by default next to the recording)")
    sd.add_argument("--note", default="")
    sd.add_argument("--no-history", action="store_true")
    sd.add_argument("--rpm", type=float, default=None, help="speed during recording: 33 (33⅓, default according to the setup) or 45 - a recording made at 45 rpm is evaluated “as at 33⅓” (not saved into the setup)")
    sd.add_argument("--workers", default=None, help="number of processes for the parallel analysis of the tracks (by default automatic according to cores and memory; "
                                                    "1 = no parallelism; environment variable VSA_WORKERS)")
    ec = sub.add_parser("eccrot", help="eccentricity: comparison of measurements with the LP rotated on the platter (off-centre LP vs turntable fault)")
    ec.add_argument("files", nargs="+", help="2-4 recordings (a whole side or just the track) - the same track with the LP rotated differently")
    ec.add_argument("--lp", required=True, choices=["ap", "ortofon"])
    ec.add_argument("--track", required=True, type=int, help="number of a long tone track (AP: 1, 8 or 10)")
    ec.add_argument("--side", default="A", choices=["A", "B"], help="LP side the track is on")
    ec.add_argument("--angles", nargs="+", type=float, required=True, help="by how many degrees the LP was rotated relative to the first measurement (the first = 0), e.g. 0 180")
    ec.add_argument("--direction", default="unknown", choices=["unknown", "ccw", "cw"],
                    help="direction in which the LP was rotated, seen from above: ccw = counter-clockwise, cw = clockwise (the platter turns clockwise). With 180° it does not matter.")
    ec.add_argument("--out", help="output PDF")
    ec.add_argument("--rpm", type=float, default=None, help="speed during recording: 33 (33⅓, default according to the setup) or 45 - a recording made at 45 rpm is evaluated “as at 33⅓” (not saved into the setup)")
    sy = sub.add_parser("synth", help="generates an “ideal” Test LP: one FLAC for each LP (AP: both sides, Ortofon: side A)")
    sy.add_argument("lp", choices=["ap", "ortofon", "all"], help="which LP (all = both)")
    sy.add_argument("--out", default=".", help="output folder (default: the current one)")
    sy.add_argument("--rate", type=int, default=192000, help="sampling rate [Hz] (default 192000)")
    sy.add_argument("--bits", type=int, default=24, choices=[16, 24], help="bit depth (default 24)")
    sy.add_argument("--ref-dbfs", type=float, default=-21.0, help="RMS of the 1 kHz reference tone per active channel [dBFS] (default −21)")
    sy.add_argument("--no-labels", action="store_true", help="do not save the file of track labels for Audacity")
    sub.add_parser("list", help="list of LPs and tracks")
    sub.add_parser("readme", help="prints the help text")
    sub.add_parser("gui", help="graphical interface (default)")
    args = ap.parse_args(argv)

    if args.cmd == "list":
        from .catalog import LPS, tracks_with_drop
        for lp in LPS:
            print(lp.name)
            for t in tracks_with_drop(lp):
                print("   %s --track %-2d  %s" % (lp.id, t.no, t.label))
        return 0
    if args.cmd == "readme":
        from .helptext import build_help
        sys.stdout.write(build_help())
        return 0
    if args.cmd == "analyze":
        import os
        from .catalog import get_track
        from .core import run_analysis
        from .report import build_report, save_pdf
        from .analyzers.common import AnalysisError
        from .wavio import WavError
        setup = _setup(args)
        track = get_track(args.lp, args.track)
        try:
            res = run_analysis(args.wav, track, setup, partner_path=args.partner, note=args.note,
                               record_history=not args.no_history, progress=lambda m: print(m, file=sys.stderr))
        except (AnalysisError, WavError) as e:
            print("ERROR: %s" % e, file=sys.stderr)
            return 2
        figs = build_report(res, setup)
        out = args.out or os.path.splitext(args.wav)[0] + "_report_%s%d.pdf" % (args.lp, args.track)
        save_pdf(figs, out, res)
        for f in res.findings:
            print("[%s] %s" % (f.level, f.text))
        print("Report saved: %s" % out)
        return 0
    if args.cmd == "synth":
        return _synth(args)
    if args.cmd == "side":
        return _side(args)
    if args.cmd == "eccrot":
        return _eccrot(args)
    from .gui import run_gui
    return run_gui()


def _synth(args):
    import os
    from . import synth
    ids = ["ap", "ortofon"] if args.lp == "all" else [args.lp]
    for lid in ids:
        out = os.path.join(args.out, synth.default_filename(lid, args.rate, args.bits))
        last = [-1]

        def prog(fr, msg):
            k = int(fr * 100)
            if k != last[0] and k % 5 == 0:
                last[0] = k
                print("  %3d %%  %s" % (k, msg), file=sys.stderr)
        try:
            r = synth.synth_lp(lid, out, fs=args.rate, bits=args.bits, ref_dbfs=args.ref_dbfs, progress=prog, labels=not args.no_labels)
        except ValueError as e:
            print("ERROR: %s" % e, file=sys.stderr)
            return 2
        m, s = divmod(int(round(r["duration_s"])), 60)
        print("Saved: %s  (%d:%02d min, %g kHz / %d bit, %.0f MB, %d tracks)" % (r["path"], m, s, r["fs"] / 1000.0, r["bits"], r["size"] / 1e6, len(r["tracks"])))
        if r["labels"]:
            print("Track labels (Audacity): %s" % r["labels"])
    return 0


def _eccrot(args):
    import os
    from .model import load_setup
    from .eccrot import run_compare
    from .analyzers.common import AnalysisError
    from .wavio import WavError
    if len(args.files) != len(args.angles):
        print("ERROR: the number of files (%d) must equal the number of angles (%d)." % (len(args.files), len(args.angles)), file=sys.stderr)
        return 2
    ccw = {"unknown": None, "ccw": True, "cw": False}[args.direction]
    out = args.out or os.path.splitext(args.files[0])[0] + "_excentricita_%s%d.pdf" % (args.lp, args.track)
    try:
        cmp, meta, path = run_compare(args.files, [a for a in args.angles], args.lp, args.track, args.side, _setup(args), ccw=ccw, out_pdf=out,
                                      progress=lambda m: print(m, file=sys.stderr))
    except (AnalysisError, WavError) as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    print("[%s, confidence %s] %s" % (cmp["verdict"], cmp.get("confidence", "?"), cmp["text"]))
    print("Report saved: %s" % path)
    return 0


def _side(args):
    import os
    from .model import load_setup
    from .sidejob import run_side_job, default_pdf_path
    from .sides import DetectionError
    from .analyzers.common import AnalysisError
    from .wavio import WavError
    from .summary import entry_level
    if args.sides == "AB":
        if len(args.files) == 1:
            jobs = [(args.files[0], ["A", "B"])]
        elif len(args.files) == 2:
            jobs = [(args.files[0], ["A"]), (args.files[1], ["B"])]
        else:
            print("ERROR: for both sides give one or two files.", file=sys.stderr)
            return 2
    else:
        if len(args.files) != 1:
            print("ERROR: for a single side give one file.", file=sys.stderr)
            return 2
        jobs = [(args.files[0], [args.sides])]
    out = args.out or default_pdf_path(jobs[0][0], [s for _, ss in jobs for s in ss])
    try:
        run = run_side_job(jobs, args.lp, _setup(args), out, progress=lambda m: print(m, file=sys.stderr), note=args.note,
                           record_history=not args.no_history, workers=args.workers)
    except (DetectionError, AnalysisError, WavError) as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    for lv, t in run.messages:
        print("[%s] %s" % (lv, t))
    for e in run.entries:
        print("  %s%2d  %-8s %s" % (e.side, e.track.no, entry_level(e), e.track.label))
    print("Report saved: %s" % out)
    for d in run.debug_files:
        print("Detection debug file (without audio): %s" % d)
    return 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()      # worker processes of the parallel analysis (needed in a frozen application, does nothing elsewhere)
    sys.exit(main())
