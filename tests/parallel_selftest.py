"""Self-test of the parallel analysis (vsa/parallel.py): the same result as with a single process, the tracking summary, recovery from a process crash,
an error of one track, cancelling, the page records in the PDF.

Standalone:  python tests/parallel_selftest.py        (takes ~3-5 min; writes into a temporary directory)
It is called from run_selftest.py as run(check, tmp_dir).
"""
import os
import shutil
import sys
import tempfile
import threading
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))


def _dump(run):
    """A comparable image of the result of a side analysis (without timestamps)."""
    from vsa import session

    def clean(d):
        if isinstance(d, dict):
            return {k: clean(v) for k, v in d.items() if k not in ("created", "audio")}
        if isinstance(d, list):
            return [clean(v) for v in d]
        return d
    return dict(messages=[list(m) for m in run.messages],
                entries=[(e.side, e.track.no, e.status, e.error, e.page_start, e.page_count,
                          clean(session.result_to_dict(e.result)) if e.result is not None else None) for e in run.entries])


def run(check, tmp):
    import contextlib
    import multiprocessing
    import numpy as np
    import make_test_wavs as gen
    from pypdf import PdfReader
    from vsa import history, parallel, session
    from vsa.model import Setup
    from vsa.sidejob import run_side_job
    from vsa.wavio import write_wav24
    os.makedirs(tmp, exist_ok=True)
    print("\n== Version 0.6.1: parallel analysis of the tracks")
    P = lambda n: os.path.join(tmp, n)          # noqa: E731
    st = Setup(arm_eff_mass_g=12, cart_mass_g=6, hardware_mass_g=1, compliance_cu=25, cart_type="MM", vtf_rec_g=1.8)

    # ---------------------------------------------------------- pure functions
    ro = parallel.requested_workers
    old_env = os.environ.pop(parallel.ENV_VAR, None)
    check("Number of processes: without an entry = automatic", ro(None) is None and ro("auto") is None and ro("0") is None and ro("") is None)
    check("Number of processes: a number and an invalid text", ro("3") == 3 and ro(4) == 4 and ro("abc") is None and ro("-2") == 1)
    os.environ[parallel.ENV_VAR] = "2"
    check("Number of processes: the environment variable VSA_WORKERS", ro(None) == 2 and ro(5) == 5)
    del os.environ[parallel.ENV_VAR]
    if old_env is not None:
        os.environ[parallel.ENV_VAR] = old_env
    gb = 1e9
    real_ram, real_cpu = parallel.total_ram, parallel.cpu_count
    try:
        parallel.cpu_count = lambda: 12
        parallel.total_ram = lambda: int(16 * gb)
        check("Auto: the cap MAX_AUTO_WORKERS with 12 cores", parallel.choose_workers([0.3 * gb] * 20) == parallel.MAX_AUTO_WORKERS)
        n = parallel.choose_workers([1.45 * gb] * 20)
        check("Auto: the memory limits the number of processes (16 GB, 120 s tracks at 192 kHz)", 4 <= n <= 6 and 20 * 0 + n * 1.45 * gb <= parallel.RAM_SHARE * 16 * gb, "n=%d" % n)
        parallel.total_ram = lambda: int(4 * gb)
        check("Auto: very little memory -> at least 1 process", parallel.choose_workers([1.45 * gb] * 20) == 1)
        parallel.total_ram = lambda: None
        parallel.cpu_count = lambda: 6
        check("Auto: 6 cores and an unknown memory -> 6 processes, not more than tasks", parallel.choose_workers([1.0] * 20) == 6 and parallel.choose_workers([1.0] * 3) == 3)
        check("A manual number: not more than tasks, 1 task = 1 process", parallel.choose_workers([1.0] * 4, 8) == 4 and parallel.choose_workers([1.0], 8) == 1)
    finally:
        parallel.total_ram, parallel.cpu_count = real_ram, real_cpu
    dur = [10, 50, 5, 30, 30]
    deps = [[], [], [], [1], [1, 3]]
    order = parallel.submit_order(dur, deps)
    pos = {i: k for k, i in enumerate(order)}
    check("The order of handing over: each task only after those it waits for; otherwise the longest first",
          sorted(order) == list(range(5)) and all(pos[d] < pos[i] for i in range(5) for d in deps[i]) and order[0] == 1, str(order))
    check("The memory estimate grows with the length of the cut-out", parallel.est_task_bytes(120 * 192000) > parallel.est_task_bytes(12 * 48000) > parallel.BASE_BYTES)

    # ---------------------------------------------------------- the same result: 1 process vs 2 processes (including the history and the tracking summary)
    x, _ = gen.make_side("ortofon", "A", 48000)
    pf = P("par_ort.wav")
    write_wav24(pf, x, 48000)
    cfg_old = os.environ.get("VSA_CONFIG_DIR")
    run_dirs_before = {d for d in os.listdir(tempfile.gettempdir()) if d.startswith("vsa_run_")}

    def go(tag, workers, **kw):
        os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_par_")        # each run starts with an empty history
        out = P("par_%s.pdf" % tag)
        t0 = time.time()
        r = run_side_job([(pf, ["A"])], "ortofon", st, out, record_history=True, workers=workers, **kw)
        hist = [(h["track"], h["key"], h["worst"], h["side"]) for h in history.load()]
        return r, out, hist, time.time() - t0
    try:
        r1, out1, h1, t1 = go("w1", 1)
        r2, out2, h2, t2 = go("w2", 2)
        print("   time: 1 process %.1f s, 2 processes %.1f s" % (t1, t2))
        d1, d2 = _dump(r1), _dump(r2)
        nok = sum(e.status == "ok" for e in r1.entries)
        check("In parallel: all tracks found and analysed (15)", nok == 15 and sum(e.status == "ok" for e in r2.entries) == 15, "%d" % nok)
        check("In parallel: the results (numbers, conclusions, texts, sides) are the same as with a single process", d1 == d2,
              "" if d1 == d2 else "a difference e.g. in %s" % [a[1] for a, b in zip(d1["entries"], d2["entries"]) if a != b][:4])
        check("In parallel: the history has the same records in the same order", h1 == h2 and len(h1) == 15, "%d/%d" % (len(h1), len(h2)))
        txt = " ".join(" ".join(e.result.history_cmp) for e in r2.entries if e.result is not None)
        check("The tracking summary (the dependency between the tracking tracks) is in the parallel run", "Tracking summary in this analysis of the side" in txt
              and "Track 14 (100 µm)" in txt, "")
        n1, n2 = len(PdfReader(out1).pages), len(PdfReader(out2).pages)
        check("PDF: the same number of pages", n1 == n2 and n1 > 30, "%d/%d" % (n1, n2))
        # page records: the first page of each track in the PDF is its title page
        rd = PdfReader(out2)
        n_sum = min(e.page_start for e in r2.entries if e.page_count)
        okp = True
        pos = n_sum
        for e in r2.entries:
            if e.page_count:
                okp &= e.page_start == pos and ("Track %d " % e.track.no) in (rd.pages[e.page_start].extract_text() or "")[:600]
                pos += e.page_count
        check("PDF: the summary is at the beginning and the track pages follow in order (page_start/page_count match)", okp and pos == n2, "summary %d pages" % n_sum)
        check("No temporary file next to the PDF", not [f for f in os.listdir(tmp) if f.endswith(".part")])
        left = [d for d in os.listdir(tempfile.gettempdir()) if d.startswith("vsa_run_") and d not in run_dirs_before]
        check("The temporary folder for sharing the recordings was deleted", not left, str(left[:3]))

        # ------------------------------------------------------ recovery: some worker process suddenly dies
        import signal
        killed = []

        def killer():
            time.sleep(6.0)
            for p in multiprocessing.active_children():
                if p.is_alive() and p.pid not in killed:
                    killed.append(p.pid)
                    try:
                        os.kill(p.pid, signal.SIGKILL)
                    except Exception:
                        pass
                    break
        if hasattr(signal, "SIGKILL"):
            th = threading.Thread(target=killer, daemon=True)
            th.start()
            r3, out3, h3, t3 = go("kill", 2)
            th.join()
            check("A worker process crash: the analysis finishes and the result is the same", bool(killed) and _dump(r3) == d1 and h3 == h1,
                  "killed process %s, %.1f s" % (killed, t3))
        # ------------------------------------------------------ the processes cannot be started
        import concurrent.futures as cf
        real_pool = cf.ProcessPoolExecutor

        def boom(*a, **k):
            raise OSError("simulated: the processes cannot be started")
        cf.ProcessPoolExecutor = boom
        try:
            r4, out4, h4, t4 = go("nopool", 3)
        finally:
            cf.ProcessPoolExecutor = real_pool
        check("The processes cannot be started: the analysis runs in the main process with the same result", _dump(r4) == d1 and h4 == h1, "%.1f s" % t4)

        # ------------------------------------------------------ an error of one track (one process: the intervention in the analyser applies)
        import vsa.core as core
        real_raw = core.analyze_raw

        def raw_bad(audio, track, setup, partner=None, **kw):
            if track.no == 10:
                raise ValueError("simulated analyser error")
            return real_raw(audio, track, setup, partner, **kw)
        core.analyze_raw = raw_bad
        try:
            r5, out5, h5, t5 = go("err", 1)
        finally:
            core.analyze_raw = real_raw
        e10 = next(e for e in r5.entries if e.track.no == 10)
        check("An error in one track: track 10 is 'error', the other 14 are fine", e10.status == "error" and sum(e.status == "ok" for e in r5.entries) == 14,
              e10.error)
        check("An error in one track: the message about an unexpected error is in the summary", any("Track 10" in m[1] and "unexpected error" in m[1] for m in r5.messages))
        txt5 = " ".join(" ".join(e.result.history_cmp) for e in r5.entries if e.track.no in (11, 12, 13, 14) and e.result is not None)
        check("An error in a tracking track does not block waiting for the others (the summary without it)", "Track 10 (" not in txt5 and "Track 14 (100 µm)" in txt5)
        check("History without the failed track", len(h5) == 14 and not [h for h in h5 if h[0] == "ortofon:10"], "%d" % len(h5))

        # ------------------------------------------------------ cancelling during the analysis
        class Stop(Exception):
            pass
        seen = []

        def prog(m):
            if "tracks done" in m:
                seen.append(m)
                raise Stop()
        out6 = P("par_cancel.pdf")
        got = None
        t0 = time.time()
        try:
            run_side_job([(pf, ["A"])], "ortofon", st, out6, record_history=False, workers=2, progress=prog)
        except Stop as ex:
            got = ex
        dt = time.time() - t0
        time.sleep(1.5)
        alive = [p for p in multiprocessing.active_children() if p.is_alive()]
        check("Cancelling: the exception gets out, no PDF stays and the processes are terminated", got is not None and not os.path.exists(out6) and not alive,
              "%.1f s, live processes: %d" % (dt, len(alive)))
        check("Cancelling: fast (it does not wait for all tracks to finish)", dt < 0.6 * t2 + 5, "%.1f s vs %.1f s" % (dt, t2))
    finally:
        os.environ["VSA_CONFIG_DIR"] = cfg_old or tempfile.mkdtemp(prefix="vsa_cfg_")

    # ---------------------------------------------------------- AP: without tracking tracks, with sweeps/tones with a partner; side A and B in two files
    xa, _ = gen.make_side("ap", "A", 48000, tone_s=12.0)
    pa = P("par_ap_A.wav")
    write_wav24(pa, xa, 48000)
    os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_par_")
    ra = run_side_job([(pa, ["A"])], "ap", st, P("par_ap_w1.pdf"), record_history=True, workers=1)
    os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_par_")
    rb = run_side_job([(pa, ["A"])], "ap", st, P("par_ap_w3.pdf"), record_history=True, workers=3)
    check("AP side A: 3 processes give the same result as 1 process", _dump(ra) == _dump(rb) and sum(e.status == "ok" for e in rb.entries) == 10,
          "%d tracks" % sum(e.status == "ok" for e in rb.entries))
    check("The session was saved also with the parallel analysis (it is possible to return to it)", bool(rb.session_id) and session.load_prior(session.list_sessions("ap", ["A"])[0]) is not None)
    os.environ["VSA_CONFIG_DIR"] = cfg_old or tempfile.mkdtemp(prefix="vsa_cfg_")
    shutil.rmtree(tmp, ignore_errors=True)
    np.seterr(all="warn")


if __name__ == "__main__":
    FAILS = []

    def check(name, cond, detail=""):
        print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail), flush=True)
        if not cond:
            FAILS.append(name)
    run(check, tempfile.mkdtemp(prefix="vsa_par_"))
    print("\nDONE:", "ALL OK" if not FAILS else "FAILURES: %s" % FAILS)
    sys.exit(1 if FAILS else 0)
