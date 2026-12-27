"""Test of the table of measured quantities and of the comparison of measurements (0.7.0): the direction better/worse, agreement with the text evaluation of a track, selection of the previous
measurement (side, speed, time, version), grouping of the history into measurements, a table with a repeated header. Fast (seconds), without recordings."""
import os, sys, tempfile, random, types
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_")
from vsa import history, quantities as Q, cmptable
from vsa.catalog import get_track
from vsa.model import Result
FAIL = []
def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond: FAIL.append(name)

print("== direction better / worse")
def j(key, cur, prev):
    return Q.judge(Q.REGISTRY[key], cur, prev)[1]
check("lower: distortion 0.30 → 0.10 % = better", j("thd_pct", 0.10, 0.30) == "better")
check("lower: distortion 0.10 → 0.30 % = worse", j("thd_pct", 0.30, 0.10) == "worse")
check("lower: crosstalk −22 → −27 dB = better (more negative)", j("xtalk_db", -27.0, -22.0) == "better")
check("lower: crosstalk −27 → −22 dB = worse", j("xtalk_db", -22.0, -27.0) == "worse")
check("higher: separation 20 → 28 dB = better", j("sep_mid_db", 28.0, 20.0) == "better")
check("higher: shape agreement 0.95 → 0.70 = worse", j("sq_corr", 0.70, 0.95) == "worse")
check("zero: speed deviation −0.30 → +0.05 % = better (closer to zero)", j("speed_err_pct", 0.05, -0.30) == "better")
check("zero: phase 0.5° → −3° = worse", j("phase_deg", -3.0, 0.5) == "worse")
check("info: a frequency is not evaluated", j("hf_peak_hz", 15000.0, 14000.0) == "info")
check("a change within the noise = no change (THD 0.100 → 0.120 %)", j("thd_pct", 0.12, 0.10) == "same")
check("the same value = no change", j("imd_pct", 0.5, 0.5) == "same")

print("== agreement with the track text (history.compare) for the main value")
random.seed(7)
bad = []
n_tr = 0
for (key, unit, lower, trk) in (("imd_pct", "%", True, ("ap", 9)), ("balance_abs", "dB", True, ("ap", 1)), ("xtalk_db", "dB", True, ("ap", 2)),
                                ("cancel_db", "dB", True, ("ap", 14)), ("dev_max_db", "dB", True, ("ap", 6)), ("wrms_pct", "%", True, ("ap", 10)),
                                ("onset_diff_abs", "dB", True, ("ap", 11)), ("bad_frac_pct", "%", True, ("ortofon", 11)), ("sq_corr", "", False, ("ortofon", 15)),
                                ("cmp_err_abs", "dB", True, ("ap", 5))):
    tr = get_track(*trk)
    for _ in range(60):
        pv = random.choice([0.0, 0.05, 0.3, 1.0, 5.0, 12.0, 30.0]) * random.choice([1, -1] if key in ("xtalk_db", "cancel_db") else [1])
        cv = pv + random.choice([-1, 1]) * random.choice([0.01, 0.05, 0.2, 0.6, 1.5, 4.0, 9.0])
        if key == "sq_corr":
            pv, cv = abs(pv) % 1.0, abs(cv) % 1.0
        res = Result(track=tr, audio=types.SimpleNamespace(stretch=1.0, path="x.wav"))
        res.key = {key: cv}
        res.primary = (key, "x", unit, lower)
        res.side_label = ""
        res.created = "2026-11-29 12:00:00"
        history.compare(res, [{"ts": "2026-11-28 12:00:00", "track": tr.key, "key": {key: pv}, "ver": "0.6.2", "stretch": 1.0, "file": "a.wav"}])
        txt = " ".join(res.history_cmp)
        text_v = "IMPROVEMENT" if "IMPROVEMENT" in txt else ("DETERIORATION" if "DETERIORATION" in txt else "no significant change")
        table_v = {"better": "IMPROVEMENT", "worse": "DETERIORATION", "same": "no significant change"}[Q.judge(Q.REGISTRY[key], cv, pv)[1]]
        n_tr += 1
        if text_v != table_v:
            bad.append((key, pv, cv, text_v, table_v))
check("the table and the text of a track evaluate the main value the same way (%d cases)" % n_tr, not bad, str(bad[:3]))

print("== selection of the previous measurement")
R = lambda **k: dict({"ts": "2026-11-20 10:00:00", "track": "ap:1", "key": {"balance_abs": 0.3}, "ver": "0.6.2", "stretch": 1.0, "side": "side A (1)", "file": "a.wav"}, **k)
recs = [R(ts="2026-11-18 10:00:00"), R(ts="2026-11-20 10:00:00"), R(ts="2026-11-21 10:00:00", stretch=1.35), R(ts="2026-11-22 10:00:00", side="side B (2)"),
        R(ts="2026-11-23 10:00:00", key={"thd_pct": 0.1}), R(ts="2026-11-30 10:00:00")]
pr = history.prev_record
check("previous = the newest older measurement (not a future one)", pr(recs, "ap:1", 1.0, "2026-11-29 10:00:00", "balance_abs", "tone", "side A (1)")["ts"] == "2026-11-20 10:00:00")
check("45 rpm is compared only with 45", pr(recs, "ap:1", 1.35, "2026-11-29 10:00:00", "balance_abs")["ts"] == "2026-11-21 10:00:00")
check("a different LP side (Ortofon A vs B) is not compared", pr(recs, "ap:1", 1.0, "2026-11-29 10:00:00", "balance_abs", "", "side B (2)")["ts"] == "2026-11-22 10:00:00"
      and pr([recs[0], recs[1]], "ap:1", 1.0, None, "balance_abs", "", "side B (2)") is None)
check("a record without the sought value is skipped", pr(recs, "ap:1", 1.0, "2026-11-29 10:00:00", "balance_abs", "", "")["ts"] == "2026-11-22 10:00:00")
check("without a predecessor = None", pr(recs, "ap:1", 1.0, "2026-11-01 00:00:00", "balance_abs") is None and pr(recs, "ap:2", 1.0) is None)
old_sweep = [R(track="ap:6", ver="0.4.0", key={"dev_max_db": 3.0})]
check("a sweep from an old version (<0.4.1) is not comparable", pr(old_sweep, "ap:6", 1.0, None, "dev_max_db", "sweep") is None and pr(old_sweep, "ap:6", 1.0, None, "dev_max_db", "tone") is not None)
res = Result(track=get_track("ortofon", 1), audio=types.SimpleNamespace(stretch=1.0, path="x.wav"))
res.key = {"dev_max_db": 1.0}; res.primary = ("dev_max_db", "x", "dB", True); res.side_label = "side A"
history.compare(res, [R(track="ortofon:1", side="side B", key={"dev_max_db": 0.5})])
check("history.compare does not compare side A with a measurement of side B", "first measurement" in " ".join(res.history_cmp), " ".join(res.history_cmp)[:80])

print("== table rows")
rows = Q.compare_rows({"thd_pct": 0.3, "peak_dbfs": -2.0, "text": "x", "active_ch": "L"}, {"thd_pct": 0.1, "balance_abs": 0.2})
ks = [r["key"] for r in rows]
check("rows in the order of the register, only known numeric quantities (one of the two sides)", ks == ["balance_abs", "thd_pct", "peak_dbfs"], str(ks))
check("a missing previous value = without evaluation, without an arrow", rows[2]["verdict"] is None and rows[2]["prev_txt"] == "-" and rows[2]["delta_txt"] == "")
check("English notation: decimal point, minus sign, arrow", rows[1]["cur_txt"] == "0.300" and rows[1]["delta_txt"] == "▲ +0.200", rows[1]["delta_txt"])
r0 = Q.compare_rows({"phase_deg": -0.0003}, {"phase_deg": 0.0004})[0]
check("−0.00 is not displayed", r0["cur_txt"] == "0.00" and "−" not in r0["delta_txt"], str((r0["cur_txt"], r0["delta_txt"])))
check("without a predecessor (prev_key=None) only the current value is displayed", Q.compare_rows({"thd_pct": 0.3}, None)[0]["prev_txt"] == "-")
check("counts of better/worse/unchanged", Q.count(Q.compare_rows({"thd_pct": 0.1, "balance_abs": 0.9, "xtalk_db": -20, "speed_err_pct": 0.5},
                                                             {"thd_pct": 0.5, "balance_abs": 0.1, "xtalk_db": -20.5, "speed_err_pct": 0.5})) == (1, 1, 2))

print("== grouping the history into measurements")
def rec(no, ts, f="a.flac", side="side A (1)", st=1.0, lp="ap"):
    return {"ts": ts, "lp": lp, "track": "%s:%d" % (lp, no), "file": "/x/" + f, "key": {"thd_pct": 0.1}, "side": side, "stretch": st, "note": ""}
H = []
for d, f in (("2026-11-20", "a.flac"), ("2026-11-25", "a.flac")):          # two analyses of the same file on different days
    for no in range(1, 6):
        H.append(rec(no, "%s 20:0%d:00" % (d, no), f))
for no in (1, 2):                                                          # a repeated analysis 10 min later = a new measurement (track 1 repeats)
    H.append(rec(no, "2026-11-25 20:%02d:00" % (15 + no)))
H.append(rec(1, "2026-11-26 09:00:00", "b.flac", side="side B (2)"))     # another side
H.append(rec(1, "2026-11-26 09:00:00", "o.flac", lp="ortofon", side="side A"))
g = cmptable.group_records(H, "ap")
check("4 AP measurements (2 days + a repetition + another side)", len(g) == 4, str([(x["start"], len(x["recs"])) for x in g]))
check("the newest measurement is first", g[0]["start"] == "2026-11-26 09:00:00" and g == sorted(g, key=lambda x: x["start"], reverse=True))
check("the Ortofon LP is not counted as AP; without the LP filter all are included", len(cmptable.group_records(H)) == 5)
check("a repeated analysis: tracks 1 and 2 form their own measurement", sorted(len(x["recs"]) for x in g) == [1, 2, 5, 5], str(sorted(len(x["recs"]) for x in g)))
ga = next(x for x in g if x["start"].startswith("2026-11-20"))
gb = next(x for x in g if x["start"].startswith("2026-11-25 20:01"))
check("common tracks = the intersection", cmptable.common_tracks(ga, gb) == [1, 2, 3, 4, 5])
H2 = [rec(1, "2026-11-20 10:00:00"), rec(2, "2026-11-20 11:00:00")]
check("a gap > 20 min = a new measurement", len(cmptable.group_records(H2, "ap")) == 2)
check("the description of the measurement contains the time, the file and the number of tracks", all(s in cmptable.group_label(ga) for s in ("2026-11-20 20:01", "a.flac", "5 tracks", "side A (1)")), cmptable.group_label(ga))

print("== both sides of the LP together (side A + side B as one measurement)")
def side_recs(day, t0, nos, f, side, base=0.1):
    out = []
    for i, no in enumerate(nos):
        r = rec(no, "%s %02d:%02d:00" % (day, t0[0], t0[1] + i), f, side=side)
        r["key"] = {"thd_pct": base}
        out.append(r)
    return out
A1 = side_recs("2026-11-25", (20, 0), range(1, 11), "A1.flac", "side A (1)", 0.30)
B1 = side_recs("2026-11-25", (20, 30), range(11, 17), "B1.flac", "side B (2)", 0.30)
A2 = side_recs("2026-11-26", (19, 0), range(1, 11), "A2.flac", "side A (1)", 0.10)
B2 = side_recs("2026-11-26", (19, 30), range(11, 17), "B2.flac", "side B (2)", 0.10)
g = cmptable.group_records(A1 + B1 + A2 + B2, "ap")
comb = [x for x in g if x.get("combined")]
check("two merged measurements (A+B by days) are added to the four sides", len(g) == 6 and len(comb) == 2, "%d / %d" % (len(g), len(comb)))
check("the merged measurement has all 16 tracks and two sides", all(len(x["recs"]) == 16 and len(x["parts"]) == 2 for x in comb))
check("the newest is first and it is the merged measurement (both sides)", g[0].get("combined") and g[0]["start"].startswith("2026-11-26"), g[0]["start"])
check("description of the merged measurement: both sides, both files, 16 tracks", all(s in cmptable.group_label(g[0]) for s in ("both sides", "A2.flac + B2.flac", "16 tracks")), cmptable.group_label(g[0]))
bl = cmptable.blocks_compare(comb[1], comb[0])
check("the comparison of merged measurements covers all 16 tracks (both sides)", len(bl) == 16, str(len(bl)))
check("merged measurement vs. one side: common tracks only of that side", cmptable.common_tracks(comb[0], next(x for x in g if not x.get("combined") and x["file"].endswith("B1.flac"))) == list(range(11, 17)))
g2 = cmptable.group_records(A1 + side_recs("2026-11-28", (20, 0), range(11, 17), "B1.flac", "side B (2)"), "ap")
check("side B more than 12 h later is not merged with A", not any(x.get("combined") for x in g2), str(len(g2)))
g3 = cmptable.group_records(A1 + side_recs("2026-11-25", (21, 0), range(1, 11), "A1b.flac", "side A (1)"), "ap")
check("the same side twice (even without a common track) is not merged", not any(x.get("combined") for x in g3))
g4 = cmptable.group_records(A1 + B1, "ap", combine=False)
check("combine=False returns only the individual sides", len(g4) == 2 and not any(x.get("combined") for x in g4))
g5 = cmptable.group_records(A1 + [dict(r, stretch=1.35) for r in B1], "ap")
check("a different rotation speed is not merged", not any(x.get("combined") for x in g5))

print("== the table in the PDF: repeated header, page break")
from vsa.report import Flow
import io
blocks = []
for no in range(1, 9):
    blocks.append(cmptable.block_from("Track %d - test" % no, Q.compare_rows({k: 0.3 for k in Q.ORDER[:14]}, {k: 0.5 for k in Q.ORDER[:14]}), "Previous measurement: x"))
flow = Flow(running="test")
cmptable.add_section(flow, blocks)
check("several pages (a page break inside the table)", len(flow.figs) >= 2, str(len(flow.figs)))
from vsa import parallel
from pypdf import PdfReader
pdf = PdfReader(io.BytesIO(parallel.render_pdf(flow.figs)))
txt = [p.extract_text() or "" for p in pdf.pages]
check("the table header is repeated on every page with the table", all("Evaluation" in t for t in txt), str([("Evaluation" in t) for t in txt]))
check("the PDF contains the word better and the values with a decimal point", any("better" in t and "0.300" in t for t in txt))
empty = Flow(running="t"); cmptable.add_section(empty, [], empty_note="nothing")
check("without data only a note (without a table)", len(empty.figs) == 1)

print("\nDONE:", "ALL OK" if not FAIL else "FAILURES: %s" % FAIL)
sys.exit(1 if FAIL else 0)
