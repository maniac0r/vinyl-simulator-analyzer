"""Parallel analysis of tracks in several processes.

One track = one task (`run_track`): a cut from the file → calculation of the analyzer → comparison with the history → drawing of the report → the PDF pages
stored in memory. The main process distributes the tasks among the worker processes and assembles the results in the original order of the tracks, so the finished report
and the history are the same as with an analysis one track at a time. The worker processes are started with the "spawn" method (safe also in an application with a Tkinter
window on macOS as well as Windows); in a frozen application (PyInstaller) multiprocessing.freeze_support() must be called at the start of the program.

The only dependency between the tracks: the summary of tracking (history.compare) needs the numbers of the earlier tracking tracks of the same analysis. Therefore every
tracking track publishes its shortened record (the file key_<no>.json in a temporary folder) right after the calculation and before the comparison with the history
waits for the records of the earlier tracking tracks. The tasks are handed to the worker processes in an order in which earlier tasks always start
before those that wait for them, so there is no danger of a deadlock.
"""
from .i18n import tl
import contextlib
import io
import json
import os
import sys
import time
import traceback
import weakref

POLL_S = 0.05
WAIT_LIMIT_S = 6 * 3600
MAX_AUTO_WORKERS = 8                 # caps for "Auto" (computers with hyperthreading report twice the cores)
RAM_SHARE = 0.55                     # share of the RAM that the worker processes may occupy at the same time
BASE_BYTES = 250e6                   # memory of a worker process without audio (Python, numpy, scipy, matplotlib)
PER_AUDIO = 6.5                      # peak memory ≈ BASE + PER_AUDIO × size of the cut (stereo float32); measured at 120 s / 192 kHz ≈ 1.4 GB

ENV_VAR = "VSA_WORKERS"              # overrides the number of processes (1 = no parallelism)


# ---------------------------------------------------------------- number of processes
def _sysctl_int(name):
    """An integer from `sysctl -n name` (macOS), or None."""
    try:
        import subprocess
        r = subprocess.run(["/usr/sbin/sysctl", "-n", name], capture_output=True, text=True, timeout=3)
        return int(r.stdout.strip()) if r.returncode == 0 else None
    except Exception:
        return None


def cpu_count():
    """Number of cores for the calculations. macOS: physical cores (hyperthreading adds almost nothing to calculations, but doubles the memory demands);
    Linux: the cores available to the process; otherwise the number of logical processors."""
    if sys.platform == "darwin":
        n = _sysctl_int("hw.physicalcpu")
        if n and n > 0:
            return n
    try:
        return max(1, len(os.sched_getaffinity(0)))
    except Exception:
        return max(1, os.cpu_count() or 1)


def _cgroup_limit():
    """Memory limit of the container/cgroup (Linux) in bytes, or None."""
    for p in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            with open(p) as f:
                v = f.read().strip()
            if v.isdigit() and int(v) < (1 << 60):
                return int(v)
        except Exception:
            continue
    return None


def total_ram():
    """RAM in bytes that the program can use (physical, with containers with a limit also that one), or None if it cannot be found out."""
    total = None
    if sys.platform == "darwin":
        total = _sysctl_int("hw.memsize")
    if not total:
        try:
            total = int(os.sysconf("SC_PAGE_SIZE")) * int(os.sysconf("SC_PHYS_PAGES"))
        except Exception:
            total = None
    if not total and sys.platform.startswith("win"):
        try:
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            ms = MS()
            ms.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                total = int(ms.ullTotalPhys)
        except Exception:
            total = None
    lim = _cgroup_limit() if sys.platform.startswith("linux") else None
    if lim and (not total or lim < total):
        total = lim
    return total or None


def est_task_bytes(n_frames, channels=2):
    """Estimate of the peak memory of a worker process when analysing a cut with `n_frames` frames."""
    return BASE_BYTES + PER_AUDIO * 4.0 * channels * float(n_frames)


def requested_workers(value=None):
    """Requested number of processes: the argument, otherwise the environment variable VSA_WORKERS; None/0/"auto" = automatic."""
    for v in (value, os.environ.get(ENV_VAR)):
        if v is None or str(v).strip().lower() in ("", "0", "auto"):
            continue
        try:
            return max(1, int(str(v).strip()))
        except ValueError:
            continue
    return None


def choose_workers(task_bytes, requested=None):
    """Number of worker processes for tasks with the estimated memory `task_bytes` (a list). Auto: the number of cores (at most MAX_AUTO_WORKERS),
    no more than the tasks and no more than fits into RAM at once (the sum of the largest tasks ≤ RAM_SHARE of the memory). A manually given number is
    reduced only according to the number of tasks."""
    n_tasks = len(task_bytes)
    if n_tasks <= 1:
        return 1
    if requested:
        return max(1, min(int(requested), n_tasks))
    n = min(cpu_count(), MAX_AUTO_WORKERS, n_tasks)
    ram = total_ram()
    if ram and n > 1:
        big = sorted(task_bytes, reverse=True)
        while n > 1 and sum(big[:n]) > RAM_SHARE * ram:
            n -= 1
    return max(1, n)


def submit_order(durations, deps):
    """Order of handing over tasks: the longest first (a faster finish), but every task only after those it waits for.
    durations - lengths of the tasks; deps[i] - list of indices of the tasks that task i waits for (all smaller than i)."""
    order, placed = [], set()

    def put(i):
        if i in placed:
            return
        placed.add(i)
        for d in sorted(deps[i]):
            put(d)
        order.append(i)

    for i in sorted(range(len(durations)), key=lambda i: (-durations[i], i)):
        put(i)
    return order


# ---------------------------------------------------------------- in-memory PDF and sharing of records
def render_pdf(figs, meta=None):
    """Renders a list of Figures into a PDF in memory (bytes)."""
    from matplotlib.backends.backend_pdf import PdfPages
    buf = io.BytesIO()
    with PdfPages(buf, metadata=meta) as pdf:
        for f in figs:
            pdf.savefig(f, dpi=150)
    return buf.getvalue()


def _key_path(key_dir, no):
    return os.path.join(key_dir, "key_%d.json" % no)


def _publish(key_dir, no, rec):
    p = _key_path(key_dir, no)
    tmp = p + ".%d.tmp" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f)
    os.replace(tmp, p)


def _wait_for(key_dir, no):
    p = _key_path(key_dir, no)
    t0 = time.time()
    while True:
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        if os.path.exists(os.path.join(key_dir, "abort")):
            raise RuntimeError(tl("The analysis was cancelled."))
        if time.time() - t0 > WAIT_LIMIT_S:
            raise RuntimeError(tl("Timed out waiting for the result of track %d.") % no)
        time.sleep(POLL_S)


_SRC = {}


def _get_src(path, stretch=1.0, comp_eq="riaa"):
    """An open AudioSource of the file `path` (this process keeps the last used one; `stretch` - a recording from 45 rpm, see AudioSource)."""
    from .audioio import AudioSource
    key = (path, float(stretch), comp_eq)
    s = _SRC.get(key)
    if s is None:
        for old in _SRC.values():
            old.close()
        _SRC.clear()
        s = _SRC[key] = AudioSource(path, stretch, comp_eq)
    return s


# ---------------------------------------------------------------- task of one track
def run_track(task, src=None):
    """A task for a worker process (or directly in the main process). `task` is a dictionary:
    path, i0, i1, partner (None | (i0, i1)), lp, no, setup, note, record_history, offset_s, side_label, detect_note, conf, manual,
    since, hist (the history - a list of records), key_dir, deps (numbers of the tracking tracks to wait for), publish (publish the record).
    Returns a dictionary (picklable): status ok|error, error, tb, result (session.result_to_dict), pdf (bytes), n_pages, record, seconds."""
    import gc
    from . import history, session
    from .analyzers.common import AnalysisError
    from .catalog import get_track
    from .core import analyze_raw
    from .report import build_report
    from .wavio import WavError
    t0 = time.time()
    tr = get_track(task["lp"], task["no"])
    out = dict(no=task["no"], status="ok", error="", tb="", result=None, pdf=None, n_pages=0, record=None, seconds=0.0, pid=os.getpid())
    published = False
    try:
        try:
            s = src if src is not None else _get_src(task["path"], task["setup"].stretch, getattr(task["setup"], "phono_eq", "riaa"))
            audio = s.cut(task["i0"], task["i1"])
            partner = s.cut(*task["partner"]) if task.get("partner") else None
            res = analyze_raw(audio, tr, task["setup"], partner, note=task["note"], offset_s=task["offset_s"],
                              side_label=task["side_label"], detect_note=task["detect_note"])
            del partner
            extra = []
            if task.get("key_dir"):
                if task.get("publish"):
                    _publish(task["key_dir"], task["no"], history.stub_record(res))
                    published = True
                for no in task.get("deps") or []:
                    rec = _wait_for(task["key_dir"], no)
                    if rec:
                        extra.append(rec)
            history.compare(res, list(task["hist"]) + extra, since=task["since"])
            conf = task["conf"]
            if conf < 0.5 and not task["manual"]:
                fs = s.fs
                if tr.no == 0:
                    res.notes.insert(0, ("warn", tl("The needle drop was found in the recording with a low confidence (%d %%) - the impact is weak; check that the section %s-%s s really contains the cartridge landing.") % (
                        int(round(100 * conf)), "%.1f" % (task["i0"] / fs), "%.1f" % (task["i1"] / fs))))
                else:
                    res.notes.insert(0, ("warn", tl("The track was found in the recording with a low confidence (%d %%) - check that the section %s-%s s corresponds to track %d.") % (
                        int(round(100 * conf)), "%.1f" % (task["i0"] / fs), "%.1f" % (task["i1"] / fs), tr.no)))
            if task["record_history"]:
                out["record"] = history.make_record(res)
            figs = build_report(res, task["setup"])
            out["pdf"] = render_pdf(figs)
            out["n_pages"] = len(figs)
            del figs
            out["result"] = session.result_to_dict(res)
        except (AnalysisError, WavError) as ex:
            out["status"], out["error"], out["record"], out["pdf"], out["n_pages"], out["result"] = "error", str(ex), None, None, 0, None
        except Exception as ex:                      # an error in one track must not bring down the whole side
            out["status"], out["error"] = "error", "%s: %s" % (type(ex).__name__, ex)
            out["kind"], out["detail"] = "unexpected", str(ex)
            out["tb"] = traceback.format_exc()
            out["record"], out["pdf"], out["n_pages"], out["result"] = None, None, 0, None
    finally:
        if task.get("key_dir") and task.get("publish") and not published:
            try:
                _publish(task["key_dir"], task["no"], None)       # the track failed: earlier waiting tracks must not wait forever
            except Exception:
                pass
    out["seconds"] = time.time() - t0
    gc.collect()
    return out


# ---------------------------------------------------------------- worker processes
def _init_worker():
    """Runs once in every worker process: lower priority (the application window stays smooth), pre-loaded modules."""
    try:
        os.nice(5)
    except Exception:
        pass
    try:
        import matplotlib
        matplotlib.use("Agg")
    except Exception:
        pass
    from . import core, history, report, session   # noqa: F401  (load in advance, not only in the first task)


def _noop():
    return os.getpid()


def _limit_threads():
    """The processes get one thread for BLAS/OpenMP - the parallelism is provided by the processes themselves (otherwise the threads would slow each other down)."""
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ.setdefault(k, "1")


@contextlib.contextmanager
def _main_hidden():
    """While the worker processes are being started it hides the main script from the "spawn" method: that would otherwise import it again in every process
    (needlessly slow - e.g. the whole Tkinter window - and with a script without `if __name__ == "__main__"` it would be run again from the start)."""
    m = sys.modules.get("__main__")
    saved = {}
    if m is not None:
        for attr in ("__spec__", "__file__"):
            if hasattr(m, attr):
                saved[attr] = getattr(m, attr)
                try:
                    setattr(m, attr, None)
                except Exception:
                    saved.pop(attr, None)
    try:
        yield
    finally:
        for attr, v in saved.items():
            try:
                setattr(m, attr, v)
            except Exception:
                pass


class _PoolFailure(Exception):
    """The worker processes failed (not an error in the analysis of a track)."""


_POOLS = weakref.WeakSet()


def abort_all():
    """Stops all running groups of processes (e.g. when the window is closed during an analysis, so that the program does not wait for the tasks to finish)."""
    for p in list(_POOLS):
        p.abort()


class TrackPool:
    """A group of worker processes. It is created at the start of the analysis (the processes start up while the tracks are being searched for) and cancelled at the end."""

    def __init__(self, n):
        import concurrent.futures as cf
        import multiprocessing as mp
        self.n = int(n)
        self.ex = None
        self.broken = False
        self.aborted = False
        _POOLS.add(self)
        if self.n <= 1:
            return
        try:
            _limit_threads()
            self.ex = cf.ProcessPoolExecutor(max_workers=self.n, mp_context=mp.get_context("spawn"), initializer=_init_worker)
            for _ in range(self.n):
                self.submit(_noop)                # starts the processes in advance
        except Exception:
            traceback.print_exc()
            self.ex = None
            self.broken = True

    def submit(self, fn, *args):
        """Hands a function to a worker process (returns a Future). The processes may start only now, which is why the main script is hidden from 'spawn'."""
        with _main_hidden():
            return self.ex.submit(fn, *args)

    @property
    def active(self):
        return self.ex is not None and not self.broken

    def run(self, tasks, order=None, on_done=None, on_start=None, src_for=None):
        """Processes the tasks (a list of dictionaries) and returns the results in the order of the tasks. `order` - the order of handing over; `on_done(i, out, n_done)` - after every
        finished task, `on_start(i)` - before a task processed in this process (called in the main thread); `src_for(path)` - an open AudioSource for processing in this process.
        If the worker processes fail to start or crash, the remaining tasks are calculated in this process."""
        if self.aborted:
            raise RuntimeError(tl("The analysis was cancelled."))
        n = len(tasks)
        outs = [None] * n
        order = list(order) if order is not None else list(range(n))
        done = 0
        if self.active:
            import concurrent.futures as cf
            futs = {}
            try:
                try:
                    for i in order:
                        futs[self.submit(run_track, tasks[i])] = i
                except Exception as ex:
                    raise _PoolFailure() from ex
                for fut in cf.as_completed(list(futs)):
                    i = futs[fut]
                    try:
                        outs[i] = fut.result()
                    except Exception as ex:
                        raise _PoolFailure() from ex
                    done += 1
                    if on_done:
                        on_done(i, outs[i], done)      # an exception from this call (e.g. a cancellation) must not pose as a crash of the processes
            except _PoolFailure:                       # a crash of a process or a failure of the data transfer (an error in the analysis of a track is caught by run_track)
                if self.aborted:
                    raise RuntimeError(tl("The analysis was cancelled."))
                traceback.print_exc()
                self._kill()
                self.broken = True
            except BaseException:
                self.abort()
                raise
        todo = [i for i in order if outs[i] is None]
        if todo and self.broken:
            for i in todo:                        # failed/not started tasks are calculated one by one here
                try:
                    os.remove(_key_path(tasks[i]["key_dir"], tasks[i]["no"]))
                except Exception:
                    pass
        for i in sorted(todo):                    # in the order of the tasks: earlier tracking tracks before those that wait for them
            tk = tasks[i]
            if on_start:
                on_start(i)
            outs[i] = run_track(tk, src=src_for(tk["path"]) if src_for else None)
            done += 1
            if on_done:
                on_done(i, outs[i], done)
        return outs

    def abort(self):
        """Cancels the running tasks (user/error): the waiting processes are terminated and the processes are stopped."""
        self.aborted = True
        self._kill()

    def _kill(self):
        ex, self.ex = self.ex, None
        if ex is None:
            return
        try:
            procs = list(getattr(ex, "_processes", {}).values())
        except Exception:
            procs = []
        try:
            ex.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        for p in procs:
            try:
                p.terminate()
            except Exception:
                pass

    def close(self):
        ex, self.ex = self.ex, None
        if ex is not None:
            try:
                ex.shutdown(wait=True)
            except Exception:
                pass
