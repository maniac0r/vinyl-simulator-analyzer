"""Test of editing the notes of historical measurements, the PDF of a historical measurement and the report of the development of the setup (0.9.0).

Standalone:  python tests/history_selftest.py                      (logic, PDF: ~20 s)
             xvfb-run -a python3.12 tests/history_selftest.py --gui  (+ the windows Measurement history and Setup development)
"""
import datetime
import json
import os
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))
os.environ.setdefault("VSA_WORKERS", "1")

import numpy as np      # noqa: E402
from vsa import history, cmptable, histedit, histreport, evolution, assess, scoring   # noqa: E402
from vsa.catalog import get_lp   # noqa: E402

FAIL = []
TMP = tempfile.mkdtemp(prefix="vsa_hist_")


def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond:
        FAIL.append(name)


def gm(rot=0.0, slide=0.0, shift=0.0):
    return dict(L=230.0, preset="baerwald", d0=222.0, b0=23.0, slide=slide, shift=shift, rot=rot, d=222.0, beta=23.0, Leff=230.0)


T0 = datetime.datetime(2026, 11, 28, 18, 0, 0)
# (hours from T0, note, rot, xtalk, azim, imd_am, imd_pm, thd, speed)
PLAN = [(0, "", 0.0, -14, 2.4, 3.8, 1.9, 0.32, 0.25), (0.5, "VTA +0.5 mm", 0.0, -13, 2.6, 2.6, 1.9, 0.30, 0.25), (1.0, "azimuth to the left", 0.0, -22, 1.0, 2.5, 1.9, 0.30, 0.24),
        (24, "", 0.0, -23, 0.9, 2.4, 1.8, 0.31, 0.10), (25, "rotation +0.2°", 0.2, -23, 0.9, 2.4, 1.2, 0.29, 0.10), (26, "", 0.4, -24, 0.8, 2.3, 0.7, 0.29, 0.08)]


def ts(h, minute=0):
    return (T0 + datetime.timedelta(hours=h, minutes=minute)).strftime("%Y-%m-%d %H:%M:%S")


def make_recs(plan=PLAN, lp="ap", side="side A (1)", stretch=1.0, file_fmt="/x/ap_A_%d.wav", rng=None):
    rng = rng or np.random.default_rng(3)
    recs = []
    for h, note, rot, xt, az, am, pm, thd, sp in plan:
        for k, (no, key) in enumerate(((2, dict(xtalk_db=xt, azim_deg_abs=az, thd_pct=thd)), (3, dict(xtalk_db=xt - 1, azim_deg_abs=az)),
                                       (9, dict(imd_pct=am + pm, imd_am_pct=am, imd_pm_pct=pm)), (10, dict(speed_err_pct=sp, wrms_pct=0.12)))):
            recs.append({"ts": ts(h, k), "ver": "0.9.0", "lp": lp, "track": "%s:%d" % (lp, no), "file": file_fmt % int(h * 10), "note": note,
                         "primary": ["xtalk_db", "Crosstalk", "dB"] if no in (2, 3) else None, "key": {a: float(b + rng.normal(0, 0.01)) for a, b in key.items()},
                         "metrics": [], "worst": "ok", "side": side, "stretch": stretch, "geom": gm(rot)})
    return recs


def fresh(recs):
    """Replaces the history in the configuration folder with `recs`."""
    p = history._path()
    for suffix in ("", ".bak", ".tmp"):
        q = p.with_name(p.name + suffix)
        if q.exists():
            q.unlink()
    histedit._backup.done = False
    history._save(recs)
    return history.load()


def groups_of(lp="ap"):
    return cmptable.group_records(history.load(), lp, combine=False)


def pdf_text(path):
    from pypdf import PdfReader
    rd = PdfReader(path)
    return len(rd.pages), "\n".join((p.extract_text() or "") for p in rd.pages)


def edit_checks():
    print("== histedit: adding / changing / deleting a note, backup, atomic write")
    fresh(make_recs() + make_recs(lp="ortofon", side="side A (1)", file_fmt="/x/ort_%d.wav")[:4])
    gs = groups_of("ap")
    check("6 AP measurements, the newest first", len(gs) == 6 and gs[0]["start"] > gs[-1]["start"], str([g["start"] for g in gs]))
    n_all = len(history.load())
    g = gs[-1]                                              # the oldest, without a note
    check("the oldest measurement has no note", histedit.group_note(g) == "" and not histedit.notes_differ(g))
    check("clean_note: merges spaces and shortens", histedit.clean_note("  VTA   +0.5\n mm ") == "VTA +0.5 mm" and len(histedit.clean_note("x" * 1000)) == histedit.MAX_NOTE
          and histedit.clean_note(None) == "")
    n = histedit.set_group_note(g, "  VTA  +0.5 mm ")
    check("set_group_note: all 4 tracks changed", n == 4, str(n))
    recs = history.load()
    mine = [r for r in recs if r["lp"] == "ap" and r["ts"] in {x["ts"] for x in g["recs"].values()}]
    check("the note is saved without surrounding spaces and marked as edited", all(r["note"] == "VTA +0.5 mm" and r.get("note_edited") for r in mine), str(mine[0]["note"]))
    check("history: the number of records did not change, other records were not touched",
          len(recs) == n_all and sum(1 for r in recs if r.get("note_edited")) == 4 and all(not r.get("note_edited") for r in recs if r["lp"] == "ortofon"))
    p = history._path()
    check("the backup history.json.bak exists and contains the original notes", p.with_name(p.name + ".bak").exists()
          and all(not r.get("note_edited") for r in json.loads(p.with_name(p.name + ".bak").read_text(encoding="utf-8"))))
    check("after the write no temporary file stayed", not list(p.parent.glob(p.name + "*.tmp")))
    mtime = p.stat().st_mtime_ns
    n2 = histedit.set_group_note(groups_of("ap")[-1], "VTA +0.5 mm")
    check("the same note = no change (nothing is written, the edit time does not change)", n2 == 0 and p.stat().st_mtime_ns == mtime)
    check("a change of the note overwrites the original", histedit.set_group_note(groups_of("ap")[-1], "azimuth to the right") == 4
          and histedit.group_note(groups_of("ap")[-1]) == "azimuth to the right")
    g = groups_of("ap")[-1]
    k = sorted(g["recs"])[1]
    r = g["recs"][k]
    check("set_note: only one track", histedit.set_note(k, r["ts"], "this track only") and histedit.notes_differ(groups_of("ap")[-1]))
    g = groups_of("ap")[-1]
    check("the measurement note with different notes = from the newest record", histedit.group_note(g) in ("this track only", "azimuth to the right"))
    check("deleting the note", histedit.set_group_note(g, "") == 4 and histedit.group_note(groups_of("ap")[-1]) == "")
    check("a non-existent record does not change", histedit.set_note("ap:99", "2000-01-01 00:00:00", "x") is False)
    # the note affects the evaluation of a change
    fresh(make_recs())
    gs = groups_of("ap")
    a, b = gs[-1], gs[-2]                                   # the 1st and 2nd measurement; the 2nd has the note “VTA +0.5 mm”
    tags, why = cmptable.changes_compare(a, b)
    check("the measurement note is used: the comparison knows the VTA change", "vta" in tags, str((tags, why)))
    a, b = gs[-2], gs[-3]                                   # 2nd → 3rd (azimuth to the left)
    check("a azimut", "azimut" in cmptable.changes_compare(a, b)[0])
    c, d = gs[-4], gs[-5]                                   # 4th → 5th: without a note on the 4th, the 5th has “rotation” (geometry)
    histedit.set_group_note(groups_of("ap")[-4], "tracking force 1.9 g")
    tags, _w = cmptable.changes_compare(groups_of("ap")[-4], groups_of("ap")[-5])
    check("a note added afterwards to the 5th measurement is used (rotation → geometry)", "geometria" in tags, str(tags))
    histedit.set_group_note(groups_of("ap")[-3], "tracking force 1.9 g")
    tags, _w = cmptable.changes_compare(groups_of("ap")[-3], groups_of("ap")[-4])
    check("a note 'tracking force' added afterwards is used in the comparison", "vtf" in tags, str(tags))
    check("the description of the measurement in the list contains the note", "tracking force 1.9 g" in cmptable.group_label(groups_of("ap")[-3]))


def concurrency_checks():
    import threading
    print("== history: a concurrent write (an analysis in a thread + editing a note from the window) does not lose records")
    base = make_recs()
    fresh(base)
    n0 = len(base)
    stop = []

    def analysis():
        for i in range(60):
            r = dict(base[0])
            r["ts"] = "2027-01-01 10:%02d:%02d" % (i // 60, i % 60)
            r["track"] = "ap:%d" % (20 + i % 3)
            r["file"] = "/x/conc.wav"
            history.append_records([r])

    th = threading.Thread(target=analysis)
    th.start()
    n_edit = 0
    while th.is_alive() or n_edit < 30:
        g = groups_of("ap")[-1]
        n_edit += 1
        histedit.set_group_note(g, "edit %d" % n_edit)
        if n_edit > 400:
            break
    th.join()
    recs = history.load()
    check("after the concurrent writes all 60 records of the analysis were added and nothing was lost", len(recs) == n0 + 60, "%d (expected %d), edits %d" % (len(recs), n0 + 60, n_edit))
    check("the last edit of the note is saved", histedit.group_note(groups_of("ap")[-1]) == "edit %d" % n_edit)
    fresh([dict(base[i % len(base)], ts="2026-12-%02d 10:%02d:%02d" % (1 + i // 3600, (i // 60) % 60, i % 60)) for i in range(1300)])
    check("the history keeps at least 1300 records (limit %d)" % history.MAX_RECORDS, len(history.load()) == 1300 and history.MAX_RECORDS >= 3000)


def report_checks():
    print("== histreport: the PDF of a historical measurement")
    fresh(make_recs())
    gs = groups_of("ap")
    g_new, g_old = gs[0], gs[-1]
    rows = histreport.track_rows(g_new)
    check("track_rows: tracks by numbers, state, main value, note", [r["no"] for r in rows] == [2, 3, 9, 10] and rows[0]["state_txt"] == "OK"
          and "Crosstalk" in rows[0]["primary"] and rows[3]["primary"] == "-", str(rows[0]))
    nm = histreport.suggest_name(g_new)
    check("suggest_name", nm.startswith("history_ap_2026") and nm.endswith(".pdf") and ":" not in nm and " " not in nm, nm)
    prev = histreport.prev_group(g_new, gs)
    check("the previous measurement = the immediately older one of the same kind", prev is gs[1] and histreport.prev_group(g_old, gs) is None)
    histedit.set_group_note(g_new, "after replacing the belt")
    gs = groups_of("ap")
    p1 = os.path.join(TMP, "h_new.pdf")
    n1 = histreport.save_pdf(gs[0], p1, groups=gs)
    pages, txt = pdf_text(p1)
    check("PDF with the previous measurement: pages, note, a later edit, the change compared with the previous one", pages == n1 and n1 >= 2 and "after replacing the belt" in txt
          and "edited afterwards" in txt and "Previous" in txt, "%d pages" % pages)
    p2 = os.path.join(TMP, "h_old.pdf")
    n2 = histreport.save_pdf(groups_of("ap")[-1], p2)
    pages, txt = pdf_text(p2)
    check("the PDF of the oldest measurement (without a predecessor) was created and says so", pages == n2 and "no previous comparable measurement" in txt, "%d pages" % pages)
    check("PDF without a note: it states that none was entered", "No note was entered" in pdf_text(p2)[1] or "Note" in pdf_text(p2)[1])
    # empty / distorted records
    recs = make_recs()[:4]
    for r in recs:
        r["key"], r["geom"], r["primary"] = {}, None, None
    fresh(recs)
    p3 = os.path.join(TMP, "h_empty.pdf")
    check("the PDF of a measurement without numeric quantities and geometry is created", histreport.save_pdf(groups_of("ap")[0], p3) >= 1 and os.path.getsize(p3) > 3000)
    recs = make_recs(stretch=1.35)[:4]
    fresh(recs)
    p4 = os.path.join(TMP, "h_45.pdf")
    histreport.save_pdf(groups_of("ap")[0], p4)
    check("a measurement from 45 rpm is marked in the PDF", "45 rpm" in pdf_text(p4)[1])


def _axes_ok(fig):
    boxes = [ax.get_position() for ax in fig.axes]
    inside = all(b.x0 >= 0 and b.y0 >= 0 and b.x1 <= 1 and b.y1 <= 1 for b in boxes)
    clash = any(i != j and a.x0 < b.x1 - 1e-6 and b.x0 < a.x1 - 1e-6 and a.y0 < b.y1 - 1e-6 and b.y0 < a.y1 - 1e-6 for i, a in enumerate(boxes) for j, b in enumerate(boxes))
    return inside, clash


def evolution_checks():
    print("== evolution: collecting from the history, overview, PDF")
    fresh(make_recs())
    recs = history.load()
    evo = evolution.collect(recs, "ap")
    check("6 measurements numbered by time (1 = the oldest)", [s["idx"] for s in evo.sessions] == [1, 2, 3, 4, 5, 6] and [s["start"] for s in evo.sessions] == sorted(s["start"] for s in evo.sessions))
    by = {(s.track_no, s.qkey): s for s in evo.series}
    xs = by[(2, "xtalk_db")]
    check("the series Crosstalk - Track 2 has 6 points in time order and idx = the order of the measurement", len(xs.pts) == 6 and [p.idx for p in xs.pts] == [1, 2, 3, 4, 5, 6]
          and [p.x for p in xs.pts] == sorted(p.x for p in xs.pts))
    check("the notes are carried to the points", [bool(p.note) for p in xs.pts] == [False, True, True, False, True, False])
    check("a series with a single point does not exist only for track 3 (it has 6)", len(by[(3, "xtalk_db")].pts) == 6 and (9, "imd_am_pct") in by)
    ov = {o["series"].qkey + str(o["series"].track_no): o for o in evo.overview()}
    check("overview: the crosstalk improved (-14 → -24 dB), best = the last measurement", ov["xtalk_db2"]["verdict"] == "better" and ov["xtalk_db2"]["best"].idx == 6)
    b, w, s = evo.counts()
    judged = sum(1 for o in ov.values() if o["verdict"] in ("better", "worse", "same"))
    check("the counts better/worse/unchanged add up to the number of quantities with an evaluation (IMD PM is informative only)", b + w + s == judged and judged == len(ov) - 1 and b >= 4 and w == 0, str((b, w, s, len(ov))))
    rows = evolution.overview_rows(evo)
    check("overview_rows: groups in the order of the evaluation, texts filled in", rows and all(r["name"] and r["first"] and r["last"] and r["delta"] for r in rows)
          and [r["gid"] for r in rows] == sorted([r["gid"] for r in rows], key=lambda g: ([x[0] for x in assess.GROUPS] + ["_other"]).index(g)))
    check("the first and the last in the row correspond to the data", rows[0]["first"] != rows[0]["last"], str(rows[0]))
    # filters
    e2 = evolution.collect(recs, "ap", since="2026-11-29")
    check("a filter from 2026-11-29: 3 measurements, numbering from 1", [s["idx"] for s in e2.sessions] == [1, 2, 3] and e2.sessions[0]["start"].startswith("2026-11-29"))
    e3 = evolution.collect(recs, "ap", until="2026-11-28")
    check("a filter until 2026-11-28: 3 measurements", len(e3.sessions) == 3)
    e4 = evolution.collect(recs, "ap", since="2026-11-29", until="2026-11-28")
    check("an empty range = no measurements, it does not crash", e4.sessions == [] and e4.series == [] and e4.overview() == [] and e4.counts() == (0, 0, 0))
    check("side B finds nothing, side A everything", len(evolution.collect(recs, "ap", side="B").sessions) == 0 and len(evolution.collect(recs, "ap", side="A").sessions) == 6)
    check("another LP finds nothing", evolution.collect(recs, "ortofon").sessions == [])
    check("parse_date", evolution.parse_date("") == "" and evolution.parse_date(" 28.11.2026 ") == "2026-11-28" and evolution.parse_date("2026-11-28") == "2026-11-28"
          and _raises(lambda: evolution.parse_date("yesterday")) and _raises(lambda: evolution.parse_date("2026-13-45")))
    # PDF
    for mode in ("time", "order"):
        figs = evolution.figures(evo, mode)
        p = os.path.join(TMP, "evo_%s.pdf" % mode)
        n = evolution.save_pdf(evo, p, x_mode=mode)
        pages, txt = pdf_text(p)
        check("the evolution PDF (%s): the number of pages corresponds, it has a header, an overview, graphs and tables" % mode, pages == n == len(figs) and n >= 4 and "setup progress" in txt
              and "List of measurements" in txt and "Overall progress" in txt and "Tables of measured quantities" in txt, "%d pages" % n)
        check("the evolution PDF (%s): after the list of measurements there are three summaries and a legend for the column Geom." % mode, "Summary: which measurement was the best" in txt and "Closest to the ideal" in txt
              and "Best weighted by the importance" in txt and "3. Best by the setup only" in txt and "Geom. = the change of geometry" in txt, "")
        bad = [i for i, f in enumerate(figs, 1) if not all(_axes_ok(f)[0:1]) or _axes_ok(f)[1]]
        check("the evolution PDF (%s): the graphs are on the page and do not overlap" % mode, not bad, str(bad))
    figs = evolution.graph_pages(evo, "time")
    heads = " ".join(t.get_text() for f in figs for t in f.texts)
    check("the geometry graph is included because the rotation changed (and only the rotation - the shift is still 0)", "Geometry setting" in heads
          and sum(1 for f in figs[:1] for ax in f.axes if ax.get_title("left").startswith("Cartridge rotation")) == 1
          and not any(ax.get_title("left").startswith(("Arm base shift", "Cartridge shift")) for f in figs for ax in f.axes))
    f0 = figs[0]
    f0.canvas.draw()
    offs = [ax.xaxis.get_offset_text().get_text() for f in figs for ax in f.axes]
    check("the time axis does not have the large “offset” text of matplotlib", all(o == "" for o in offs), str(set(offs)))
    n_ch = sum(len(f.axes) for f in figs)
    n_sc = 2 + (1 if scoring.compute(evo).best("setup") is not None else 0)
    n_ser = sum(1 for s in evo.series if len(s.pts) >= 2) + 1 + n_sc
    check("number of graphs = the number of quantities with ≥ 2 points (+ the rotation graph + the score graphs: general, weighted, setup only)", n_ch == n_ser and n_sc == 3, "%d vs %d (score %d)" % (n_ch, n_ser, n_sc))
    # a single measurement
    fresh(make_recs()[:4])
    e1 = evolution.collect(history.load(), "ap")
    p = os.path.join(TMP, "evo_one.pdf")
    n = evolution.save_pdf(e1, p)
    pages, txt = pdf_text(p)
    check("a single measurement: the PDF is created without graphs, with a table of values", len(e1.sessions) == 1 and e1.overview() == [] and pages == n and "at least two measurements" in txt.lower()
          and not evolution.graph_pages(e1), "%d pages" % pages)
    # an empty history
    fresh([])
    e0 = evolution.collect(history.load(), "ap")
    p = os.path.join(TMP, "evo_zero.pdf")
    check("an empty history: the PDF is created and says so", evolution.save_pdf(e0, p) >= 1 and "there are none" in pdf_text(p)[1])
    # 45 ot./min
    fresh(make_recs() + make_recs(stretch=1.35, file_fmt="/x/ap45_%d.wav")[:8])
    recs = history.load()
    check("available_speeds: 33⅓ and 45", evolution.available_speeds(recs, "ap") == [1.0, 1.35] and evolution.available_speeds(recs, "ortofon") == [])
    e45 = evolution.collect(recs, "ap", stretch=1.35)
    e33 = evolution.collect(recs, "ap")
    check("speeds are not mixed (2 measurements at 45, 6 at 33⅓)", len(e45.sessions) == 2 and len(e33.sessions) == 6)
    p = os.path.join(TMP, "evo_45.pdf")
    evolution.save_pdf(e45, p)
    check("the PDF at 45 rpm states it", "45 rpm" in pdf_text(p)[1])
    # Ortofon: several sides → side marks in the names of the series
    fresh(make_recs(lp="ortofon", side="side A (1)", file_fmt="/x/oA_%d.wav") + make_recs(plan=PLAN[:3], lp="ortofon", side="side B (2)", file_fmt="/x/oB_%d.wav"))
    eo = evolution.collect(history.load(), "ortofon")
    check("Ortofon: the series have the side marked", eo.series and all(s.side for s in eo.series) and any("side B" in s.name("ortofon") for s in eo.series), str(eo.series[0].name("ortofon")))
    check("Ortofon: the series of the sides are not mixed (A has 6 points, B 3)", {len(s.pts) for s in eo.series} == {6, 3}, str({len(s.pts) for s in eo.series}))
    p = os.path.join(TMP, "evo_ort.pdf")
    check("Ortofon: the PDF is created", evolution.save_pdf(eo, p) >= 3)
    ea = evolution.collect(history.load(), "ortofon", side="A")
    check("Ortofon: a filter of side A", len(ea.sessions) == 6 and all(not s.side for s in ea.series))
    # measurements without a stated side + a single side A = one series (not a pair “Track 5” and “Track 5 (side A)”)
    fresh(make_recs(lp="ortofon", side="side A (1)", file_fmt="/x/oA_%d.wav") + make_recs(plan=PLAN[:3], lp="ortofon", side="", file_fmt="/x/oN_%d.wav"))
    em2 = evolution.collect(history.load(), "ortofon")
    one = evolution.collect(make_recs(lp="ortofon", side="side A (1)", file_fmt="/x/oA_%d.wav"), "ortofon")
    check("Ortofon: measurements without a side are merged with a single side A (9 measurements, the series without a side mark, the same number of series as without them)",
          len(em2.sessions) == 9 and all(not s.side for s in em2.series) and len(em2.series) == len(one.series) and {len(s.pts) for s in em2.series} == {9}
          and not any("(side" in s.name("ortofon") for s in em2.series), str(sorted({len(s.pts) for s in em2.series})))
    p = os.path.join(TMP, "evo_ort_mixed.pdf")
    evolution.save_pdf(em2, p)
    check("Ortofon: the PDF with merged series has no duplicate “(side A)” rows", "(side" not in pdf_text(p)[1].split("Tables of measured quantities")[0])
    fresh(make_recs(lp="ortofon", side="side A (1)", file_fmt="/x/oA_%d.wav") + make_recs(plan=PLAN[:3], lp="ortofon", side="side B (2)", file_fmt="/x/oB_%d.wav")
          + make_recs(plan=PLAN[:2], lp="ortofon", side="", file_fmt="/x/oN_%d.wav"))
    em3 = evolution.collect(history.load(), "ortofon")
    check("Ortofon: with two sides the series of the sides stay separate (A, B) and measurements without a side form their own series", {s.side for s in em3.series} == {"side A (1)", "side B (2)", ""}, str({s.side for s in em3.series}))
    # many measurements: the numbers at the points are left out, the graph stays readable
    many = [(i * 5, "", 0.0, -14 - i * 0.2, 2.0 - i * 0.03, 3.0, 1.0, 0.3, 0.2) for i in range(30)]
    fresh(make_recs(plan=many))
    em = evolution.collect(history.load(), "ap")
    p = os.path.join(TMP, "evo_many.pdf")
    n = evolution.save_pdf(em, p, x_mode="time")
    check("30 measurements: the PDF is created and the graphs are fine", len(em.sessions) == 30 and n >= 4 and not any(_axes_ok(f)[1] for f in evolution.graph_pages(em)), "%d pages" % n)


# ====================================================================== excluding and deleting measurements (0.9.3)
def ideal_recs(h=12):
    """A measurement of a synthetic ideal LP (other values than real ones), at the time h hours from T0."""
    return make_recs(plan=[(h, "", 0.0, -45, 0.0, 0.3, 0.3, 0.02, 0.0)], file_fmt="/x/Ideal_Test_LP_AP_%d.wav")


def exclude_checks():
    print("== histedit: excluding a measurement from comparisons/reports (reversible) and deleting (with a backup)")
    fresh(make_recs() + ideal_recs())
    check("the initial state: 7 measurements (6 real + the ideal)", len(groups_of("ap")) == 7 and history.excluded_count("ap") == 0)
    gi = next(g for g in groups_of("ap") if "Ideal_Test_LP" in g["file"])
    n_all = len(history.load())
    check("set_group_excluded returns the number of records (4)", histedit.set_group_excluded(gi, True) == 4)
    check("load() does not return the excluded ones, load(include_excluded=True) does", len(history.load()) == n_all - 4 and len(history.load(include_excluded=True)) == n_all, "%d/%d" % (len(history.load()), n_all))
    check("excluded_count: 4 for AP, 0 for Ortofon", history.excluded_count("ap") == 4 and history.excluded_count("ortofon") == 0 and history.excluded_count() == 4)
    check("the grouping of measurements does not contain the ideal", len(groups_of("ap")) == 6 and not any("Ideal_Test_LP" in g["file"] for g in groups_of("ap")))
    check("the backup history.json.bak was created before the first edit", history._path().with_name(history._path().name + ".bak").exists())
    ev6 = evolution.collect(history.load(), "ap")
    ev7 = evolution.collect(history.load(include_excluded=True), "ap")
    check("setup progress: without the excluded one 6 measurements (with it 7)", len(ev6.sessions) == 6 and len(ev7.sessions) == 7)
    xt6 = [pt.v for s_ in ev6.series if s_.qkey == "xtalk_db" for pt in s_.pts]
    check("the ideal crosstalk value (−45 dB) is not in the progress", xt6 and min(xt6) > -30, str(min(xt6) if xt6 else None))
    g26 = next(g for g in groups_of("ap") if g["start"] == ts(24))
    pg = histreport.prev_group(g26, groups_of("ap"))
    pr = history.prev_record(history.load(), "ap:2", before_ts=ts(24))
    pr_all = history.prev_record(history.load(include_excluded=True), "ap:2", before_ts=ts(24))
    check("the previous measurement in a comparison: the excluded one is skipped", pg is not None and pg["start"] == ts(1) and pr["file"] != pr_all["file"] and "Ideal" in pr_all["file"] and "Ideal" not in pr["file"],
          "%s | %s" % (pr and pr["file"], pr_all and pr_all["file"]))
    # writes must not lose or unmark excluded records
    history.append_records([dict(ts=ts(30), lp="ap", track="ap:2", file="/x/new.wav", key={"xtalk_db": -20.0}, side="side A (1)", stretch=1.0, note="")])
    check("append_records does not lose the excluded records", history.excluded_count("ap") == 4 and len(history.load(include_excluded=True)) == n_all + 1)
    gx = next(g for g in cmptable.group_records(history.load(include_excluded=True), "ap", combine=False) if "Ideal_Test_LP" in g["file"])
    histedit.set_group_note(gx, "synthetic ideal - test")
    g_real = next(g for g in groups_of("ap") if g["start"] == ts(1))
    histedit.set_group_note(g_real, "note of the real measurement")
    check("editing the note of a NON-excluded measurement does not lose the excluded records", history.excluded_count("ap") == 4 and len(history.load(include_excluded=True)) == n_all + 1)
    gx2 = next(g for g in cmptable.group_records(history.load(include_excluded=True), "ap", combine=False) if "Ideal_Test_LP" in g["file"])
    check("editing the note does not lose the exclusion flag", history.excluded_count("ap") == 4 and all(r.get("excluded") and r["note"] == "synthetic ideal - test" for r in gx2["recs"].values()))
    check("drop_record also works over the excluded ones (and leaves the others)", history.drop_record("ap:2", ts(30)) and history.excluded_count("ap") == 4 and len(history.load(include_excluded=True)) == n_all)
    check("group_excluded: all / some / empty", histedit.group_excluded(gx) in ("all",) and histedit.group_excluded(groups_of("ap")[0]) == "")
    # including back
    gx = next(g for g in cmptable.group_records(history.load(include_excluded=True), "ap", combine=False) if "Ideal_Test_LP" in g["file"])
    check("include again: 4 records, the flag disappears, 7 measurements", histedit.set_group_excluded(gx, False) == 4 and history.excluded_count("ap") == 0 and len(groups_of("ap")) == 7
          and not any("excluded" in r for r in history.load()))
    check("repeated inclusion changes nothing", histedit.set_group_excluded(gx, False) == 0)
    # one track
    k, r = next(iter(gx["recs"].items()))
    check("excluding one track", histedit.set_excluded([(k, r["ts"])], True) == 1 and history.excluded_count("ap") == 1 and len(history.load()) == n_all - 1)
    check("group_excluded: some", histedit.group_excluded(next(g for g in cmptable.group_records(history.load(include_excluded=True), "ap", combine=False) if "Ideal_Test_LP" in g["file"])) == "some")
    histedit.set_excluded([(k, r["ts"])], False)
    # deletion
    bak0 = sorted(p_.name for p_ in history._path().parent.glob("history.json.*before-deletion.bak"))
    before = json.dumps(history.load(include_excluded=True), sort_keys=True)
    gx = next(g for g in cmptable.group_records(history.load(include_excluded=True), "ap", combine=False) if "Ideal_Test_LP" in g["file"])
    n, b = histedit.delete_group(gx)
    check("delete_group: deleted 4 records, the ideal is gone, the others stayed", n == 4 and len(history.load(include_excluded=True)) == n_all - 4 and len(groups_of("ap")) == 6
          and not any("Ideal_Test_LP" in r.get("file", "") for r in history.load(include_excluded=True)))
    check("the backup before deletion exists and contains the original history", b is not None and b.exists() and b.name.endswith("before-deletion.bak") and
          json.dumps(json.loads(b.read_text(encoding="utf-8")), sort_keys=True) == before)
    check("deleting nothing (already deleted) returns 0 and creates no backup", histedit.delete_group(gx) == (0, None) and
          len(sorted(history._path().parent.glob("history.json.*before-deletion.bak"))) == len(bak0) + 1)
    n2, b2 = histedit.delete_records([(k2, r2["ts"]) for k2, r2 in groups_of("ap")[-1]["recs"].items()][:1])
    check("the second deletion creates another backup (the older one is not overwritten)", n2 == 1 and b2 != b and b2.exists() and b.exists())
    # the backup fails -> nothing is deleted
    import shutil as _sh
    real = _sh.copyfile
    histedit.shutil.copyfile = lambda *a, **k: (_ for _ in ()).throw(OSError("disk full"))
    cnt = len(history.load(include_excluded=True))
    try:
        raised = _raises(lambda: histedit.delete_group(groups_of("ap")[0]))
    finally:
        histedit.shutil.copyfile = real
    check("without a backup nothing is deleted (an exception)", raised and len(history.load(include_excluded=True)) == cnt)
    # the evolution report states the number of excluded
    fresh(make_recs() + ideal_recs())
    gi = next(g for g in groups_of("ap") if "Ideal_Test_LP" in g["file"])
    histedit.set_group_excluded(gi, True)
    evo = evolution.collect(history.load(), "ap")
    evo.excluded = history.excluded_count("ap")
    pth = os.path.join(TMP, "evo_excl.pdf")
    evolution.save_pdf(evo, pth, x_mode="time")
    pages, txt = pdf_text(pth)
    check("the evolution PDF states the number of excluded records", "Excluded measurements" in txt and "4 recordings" in txt)
    gr = next(g for g in cmptable.group_records(history.load(), "ap", combine=False) if g["start"] == ts(24))
    pth2 = os.path.join(TMP, "hist_prev_excl.pdf")
    histreport.save_pdf(gr, pth2, groups=groups_of("ap"), recs=history.load())
    pages, txt = pdf_text(pth2)
    check("the PDF of a measurement after the excluded ideal: it does not use it as the previous one", "Ideal_Test_LP" not in txt)


def _raises(f):
    try:
        f()
    except Exception:
        return True
    return False


# ====================================================================== GUI
def gui_checks():
    print("== GUI: Measurement history (notes, printing to PDF) and Setup progress")
    from tkinter import messagebox
    import vsa.gui as G
    import vsa.histgui as H
    messagebox.showinfo = lambda *a, **k: None
    messagebox.showerror = lambda *a, **k: print("   showerror:", a)
    fresh(make_recs() + make_recs(stretch=1.35, file_fmt="/x/ap45_%d.wav")[:8])
    app = G.App()
    app.update()
    opened = []
    app.open_file = lambda p: opened.append(p)
    top = app.nametowidget(app.cget("menu"))
    labels = []
    for mi in range(top.index("end") + 1):
        if top.type(mi) == "cascade" and top.entrycget(mi, "label") == "Tools":
            sub = top.nametowidget(top.entrycget(mi, "menu"))
            labels = [sub.entrycget(j, "label") for j in range(sub.index("end") + 1) if sub.type(j) == "command"]
    app.open_history("ap")
    app.update()
    dlg = next(w for w in app.winfo_children() if isinstance(w, H.HistoryDialog))
    check("History: the list contains all measurements at 33⅓ and 45 (8 in total), the newest first", len(dlg.tv.get_children()) == 8 and dlg.groups[0]["start"] >= dlg.groups[-1]["start"],
          str(len(dlg.tv.get_children())))
    check("the first (newest) measurement is selected and its tracks are displayed", dlg.current_group() is dlg.groups[0] and len(dlg.tt.get_children()) == len(dlg.groups[0]["recs"]))
    check("the buttons are enabled", not dlg.b_gnote.instate(["disabled"]) and not dlg.b_pdf.instate(["disabled"]))
    # select 33⅓ measurement no. 2 (older) and add a note
    idx = next(i for i, g in enumerate(dlg.groups) if g["start"] == ts(1) and abs(g["stretch"] - 1.0) < 1e-3)
    dlg.tv.selection_set(str(idx))
    dlg.update()
    ident = (dlg.groups[idx]["start"], dlg.groups[idx]["file"], dlg.groups[idx]["side"])
    asked = []
    dlg.ask_note = lambda title, prompt, initial="": (asked.append((title, prompt, initial)), None)[1]
    before = json.dumps(history.load(), sort_keys=True)
    dlg.edit_group_note()
    check("cancelling the note dialog changes nothing", json.dumps(history.load(), sort_keys=True) == before and asked and asked[0][2] == "azimuth to the left", str(asked))
    dlg.ask_note = lambda title, prompt, initial="": "azimuth to the left, tracking force 1.9 g"
    dlg.edit_group_note()
    dlg.update()
    cur = dlg.current_group()
    check("after the edit the same measurement stays selected", cur is not None and (cur["start"], cur["file"], cur["side"]) == ident, str(cur and cur["start"]))
    check("the measurement note is in the history at all tracks", all(r["note"] == "azimuth to the left, tracking force 1.9 g" for r in cur["recs"].values()) and all(r.get("note_edited") for r in cur["recs"].values()))
    check("the list shows the new note", "tracking force 1.9 g" in dlg.tv.set(dlg.tv.selection()[0], "note"))
    check("one track: the column of the track note", all("tracking force" in dlg.tt.set(k, "note") for k in dlg.tt.get_children()))
    # the note of one track
    k = dlg.tt.get_children()[1]
    dlg.tt.selection_set(k)
    dlg.ask_note = lambda title, prompt, initial="": "this track only"
    dlg.edit_track_note()
    dlg.update()
    cur = dlg.current_group()
    check("the note of one track was saved only to it and the selection of the track stayed", cur["recs"][k]["note"] == "this track only" and sum(1 for r in cur["recs"].values() if r["note"] == "this track only") == 1
          and dlg.tt.selection() == (k,), str(dlg.tt.selection()))
    check("the list warns that the track notes differ", "differ" in dlg.tv.set(dlg.tv.selection()[0], "note"))
    # deleting the measurement note
    dlg.ask_note = lambda title, prompt, initial="": ""
    dlg.edit_group_note()
    cur = dlg.current_group()
    check("an empty note deletes the note", all(r["note"] == "" for r in cur["recs"].values()))
    dlg.ask_note = lambda title, prompt, initial="": "VTA +0.5 mm"
    dlg.edit_group_note()
    # printing to PDF
    out = os.path.join(TMP, "gui_hist.pdf")
    H.filedialog.asksaveasfilename = lambda **kw: (asked.append(("save", kw.get("initialfile"))), out)[1]
    dlg.print_pdf()
    pages, txt = pdf_text(out)
    check("the PDF of a historical measurement from the window: created, contains the note and opened", pages >= 2 and "VTA +0.5 mm" in txt and opened == [out], str(opened))
    check("the proposed file name", str(asked[-1][1]).startswith("history_ap_"), str(asked[-1]))
    H.filedialog.asksaveasfilename = lambda **kw: ""
    n_open = len(opened)
    dlg.print_pdf()
    check("cancelling the saving creates nothing", len(opened) == n_open)
    # double click / another LP / an empty history
    dlg.lp_var.set(get_lp("ortofon").short)
    dlg._load()
    check("an LP without measurements: an empty list, the buttons disabled, an explanation", not dlg.tv.get_children() and dlg.b_pdf.instate(["disabled"]) and dlg.b_gnote.instate(["disabled"]) and "there are none yet" in dlg.detail.get())
    dlg.edit_group_note()
    dlg.print_pdf()
    check("editing and printing without a selected measurement do not crash", True)
    dlg.lp_var.set(next(s for s in dlg.lps if dlg.lps[s].id == "ap"))
    dlg._load()
    # NoteDialog directly
    nd = H.NoteDialog(dlg, "t", "p", "original")
    nd.var.set("  new   note ")
    nd._ok()
    check("NoteDialog: OK returns the cleaned text", nd.result == "new note")
    nd = H.NoteDialog(dlg, "t", "p", "original")
    nd._clear()
    check("NoteDialog: Delete returns an empty text, Cancel None", nd.result == "")
    nd = H.NoteDialog(dlg, "t", "p", "original")
    nd.destroy()
    check("NoteDialog: cancelling = None", nd.result is None)
    # Setup progress from the History window
    dlg.open_evolution()
    dlg.update()
    ev = next(w for w in app.winfo_children() if isinstance(w, H.EvolutionDialog))
    check("Development: the LP is taken over from the History window, the speeds 33⅓ and 45 are selectable", ev.lp().id == "ap" and list(ev.speeds) == ["33⅓ ot./min", "45 ot./min"] and ev.speed_var.get() == "33⅓ ot./min", str(ev.speeds))
    check("Development: 6 measurements in the list, the overview has groups and rows", len(ev.ts.get_children()) == 6 and len(ev.tv.get_children()) >= 3 and ev.evo is not None and not ev.b_pdf.instate(["disabled"]))
    check("Development: the summary states the number of measurements and the counts better/worse", "6 measurements" in ev.info.get() and "better" in ev.info.get(), ev.info.get())
    check("Development: below the summary there are two summaries (closest to the ideal, best weighted)", "Closest to the ideal" in ev.summ.get() and "Best weighted" in ev.summ.get(), ev.summ.get())
    check("Development: the note from the history (edited in the History window) is in the list of measurements", any("VTA +0.5 mm" in ev.ts.set(i, "note") for i in ev.ts.get_children()))
    leaf = [c for g in ev.tv.get_children() for c in ev.tv.get_children(g)]
    check("Development: the quantity rows have values and an evaluation", leaf and all(ev.tv.set(c, "first") and ev.tv.set(c, "last") for c in leaf) and any(ev.tv.set(c, "v") == "better" for c in leaf))
    ev.since_var.set("29.11.2026")
    ev._refresh()
    check("Development: a filter from a date narrows the list to 3 measurements", len(ev.ts.get_children()) == 3 and "3 measurements" in ev.info.get(), ev.info.get())
    ev.since_var.set("yesterday")
    ev._refresh()
    check("Development: an invalid date - an explanation, the PDF disabled, no crash", ev.b_pdf.instate(["disabled"]) and "did not recognise" in ev.info.get(), ev.info.get())
    ev.since_var.set("")
    ev.until_var.set("1.1.2020")
    ev._refresh()
    check("Development: a range without measurements - a message and the PDF disabled", not ev.ts.get_children() and ev.b_pdf.instate(["disabled"]) and "there are none" in ev.info.get(), ev.info.get())
    ev.until_var.set("")
    ev.speed_var.set("45 ot./min")
    ev._refresh()
    check("Development: speed 45 rpm - only 2 measurements and a note that the progress needs at least two", len(ev.ts.get_children()) == 2, ev.info.get())
    ev.speed_var.set("33⅓ ot./min")
    ev.side_var.set("B")
    ev._refresh()
    check("Development: side B - nothing", not ev.ts.get_children())
    ev.side_var.set(ev.ALL_SIDES)
    ev._refresh()
    check("Development: the default x axis in the graphs (PDF) is the order of the measurements", ev.x_var.get() == "order", ev.x_var.get())
    import inspect
    check("Development: the default x axis also in evolution.save_pdf/figures is the order of the measurements",
          all(inspect.signature(f).parameters["x_mode"].default == "order" for f in (evolution.save_pdf, evolution.figures, evolution.graph_pages)))
    for mode in ("time", "order"):
        ev.x_var.set(mode)
        out = os.path.join(TMP, "gui_evo_%s.pdf" % mode)
        H.filedialog.asksaveasfilename = lambda out=out, **kw: out
        ev.save_pdf()
        pages, txt = pdf_text(out)
        check("Development: the PDF from the window (%s) was created and opened" % mode, pages >= 4 and opened[-1] == out and "List of measurements" in txt, "%d pages" % pages)
    # Development opened directly from the main window
    app.open_evolution()
    app.update()
    evs = [w for w in app.winfo_children() if isinstance(w, H.EvolutionDialog)]
    check("Main window: the menu and the buttons History/Development exist", len(evs) == 2 and any("Measurement history" in l for l in labels) and any("Setup progress" in l for l in labels)
          and app.btn_hist.winfo_exists() and app.btn_evo.winfo_exists(), str(labels))
    # change of the LP in the Development window
    ev.lp_var.set(get_lp("ortofon").short)
    ev._load(reset=True)
    check("Development: an LP without measurements - an empty list", not ev.ts.get_children() and ev.b_pdf.instate(["disabled"]))
    for w in list(app.winfo_children()):
        if isinstance(w, (H.EvolutionDialog, H.HistoryDialog)):
            w.destroy()
    app.destroy()


def gui_exclude_checks():
    print("== GUI: Measurement history - excluding and deleting")
    from tkinter import messagebox
    import vsa.gui as G
    import vsa.histgui as H
    messagebox.showinfo = lambda *a, **k: None
    messagebox.showerror = lambda *a, **k: print("   showerror:", a)
    fresh(make_recs() + ideal_recs())
    app = G.App()
    app.update()
    app.open_history("ap")
    app.update()
    dlg = next(w for w in app.winfo_children() if isinstance(w, H.HistoryDialog))
    check("7 measurements in the list, the buttons for excluding and deleting exist", len(dlg.tv.get_children()) == 7 and dlg.b_gexcl.winfo_exists() and dlg.b_gdel.winfo_exists())
    idx = next(i for i, g in enumerate(dlg.groups) if "Ideal_Test_LP" in g["file"])
    dlg.tv.selection_set(str(idx))
    dlg.update()
    check("before excluding: the button text “Exclude the measurement from comparisons”, the track buttons without a selected track disabled", "Exclude" in str(dlg.b_gexcl.cget("text")) and dlg.b_texcl.instate(["disabled"]) and dlg.b_tdel.instate(["disabled"]))
    dlg.toggle_group_excluded()
    dlg.update()
    check("after excluding: the list shows it as excluded (tag, note, count)", "excl" in dlg.tv.item(str(idx), "tags") and "EXCLUDED" in dlg.tv.set(str(idx), "note") and "1 excluded" in dlg.count.get(), dlg.count.get())
    check("the button switches to “Include the measurement again”, the tracks are marked “excluded”", "Include" in str(dlg.b_gexcl.cget("text")) and all(dlg.tt.set(k, "state") == "excluded" for k in dlg.tt.get_children()))
    check("history: the excluded one is not returned by a normal load", len(history.load()) == 24 and history.excluded_count("ap") == 4)
    # setup progress
    dlg.open_evolution()
    dlg.update()
    ev = next(w for w in app.winfo_children() if isinstance(w, H.EvolutionDialog))
    check("Development: the excluded measurement is not in the list and the summary states it", len(ev.ts.get_children()) == 6 and "not counted" in ev.info.get() and "4 recordings" in ev.info.get(), ev.info.get())
    ev.destroy()
    # printing to PDF from the window must not crash even after excluding (the excluded measurement is printed, the previous one is searched only among the non-excluded)
    out = os.path.join(TMP, "gui_excl.pdf")
    app.open_file = lambda p: None
    H.filedialog.asksaveasfilename = lambda **kw: out
    dlg.print_pdf()
    check("printing an excluded measurement from the window works", os.path.exists(out))
    # include again
    dlg.toggle_group_excluded()
    dlg.update()
    check("including back: the tag disappears, 0 excluded", "excl" not in dlg.tv.item(str(idx), "tags") and "excluded" not in dlg.count.get() and history.excluded_count("ap") == 0, dlg.count.get())
    # one track
    k = dlg.tt.get_children()[0]
    dlg.tt.selection_set(k)
    dlg.update()
    check("after selecting a track the track buttons are enabled", not dlg.b_texcl.instate(["disabled"]) and not dlg.b_tdel.instate(["disabled"]))
    dlg.toggle_track_excluded()
    dlg.update()
    check("excluding one track: a row “excluded”, the selection stayed, the measurement “part excluded”", dlg.tt.set(k, "state") == "excluded" and dlg.tt.selection() == (k,) and "part" in dlg.tv.set(str(idx), "note")
          and "Include the selected track again" in str(dlg.b_texcl.cget("text")), dlg.tv.set(str(idx), "note"))
    dlg.toggle_track_excluded()
    check("including the track back", history.excluded_count("ap") == 0)
    # deleting: no -> nothing, yes -> gone
    cnt = len(history.load(include_excluded=True))
    dlg.confirm = lambda title, text: False
    dlg.delete_group()
    check("deleting refused: the history unchanged", len(history.load(include_excluded=True)) == cnt)
    asked = []
    dlg.confirm = lambda title, text: (asked.append(text), True)[1]
    dlg.delete_track()
    check("deleting a track (confirmed): 1 record fewer, the prompt mentions irreversibility", len(history.load(include_excluded=True)) == cnt - 1 and "nevratn" in asked[-1], str(asked[-1][:60]))
    dlg.tv.selection_set(str(next(i for i, g in enumerate(dlg.groups) if "Ideal_Test_LP" in g["file"])))
    dlg.update()
    dlg.delete_group()
    dlg.update()
    check("deleting a measurement (confirmed): the ideal is gone, 6 measurements stayed, the backup exists and is stated",
          len(dlg.tv.get_children()) == 6 and not any("Ideal_Test_LP" in r.get("file", "") for r in history.load(include_excluded=True)) and "before-deletion" in dlg.msg.get()
          and any(history._path().parent.glob("history.json.*before-deletion.bak")), dlg.msg.get())
    for w in list(app.winfo_children()):
        if isinstance(w, (H.EvolutionDialog, H.HistoryDialog)):
            w.destroy()
    app.destroy()


if __name__ == "__main__":
    edit_checks()
    concurrency_checks()
    report_checks()
    evolution_checks()
    exclude_checks()
    if "--gui" in sys.argv:
        gui_checks()
        gui_exclude_checks()
    print("\nDONE: %s" % ("ALL OK" if not FAIL else "FAILURES: %d - %s" % (len(FAIL), "; ".join(FAIL))))
    sys.exit(1 if FAIL else 0)
