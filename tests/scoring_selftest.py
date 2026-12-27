"""The summary evaluation of the measurements from the history (0.9.5): the score, the group weights, identical measurements, incomplete measurements, the PDF summary and the legend of the column Geom.
Since 0.9.9: merging sides A+B of the same recording and the “setup only” score (without speed, eccentricity, needle drop and clipped tracks).

Run: python3 tests/scoring_selftest.py
"""
import datetime
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))

from vsa import evolution, scoring                                  # noqa: E402
from vsa.evolution import Evolution, Series, Point                  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print("   %s %s%s" % ("OK  " if ok else "FAIL", name, ("" if ok else "  → " + str(detail))))
    if not ok:
        FAILS.append(name)


def make_evo(n, series, geom=None):
    """series: {(track, qkey): {idx: value}}; geom: None or dict(rot, slide, shift) for all measurements."""
    evo = Evolution(lp_id="ortofon", side="A")
    t0 = datetime.datetime(2026, 12, 1, 10, 0, 0)
    for i in range(1, n + 1):
        x = t0 + datetime.timedelta(hours=i)
        evo.sessions.append(dict(idx=i, start=x.strftime("%Y-%m-%d %H:%M:%S"), x=x, side="side A", file="m%d.wav" % i, note="", notes_differ=False,
                                 geom=dict(geom) if geom else None, n=3, tracks=[]))
    for (tr, qk), d in series.items():
        s = Series(track_key="ortofon:%d" % tr, side="", qkey=qk)
        for i, v in sorted(d.items()):
            s.pts.append(Point(x=evo.sessions[i - 1]["x"], idx=i, v=v))
        evo.series.append(s)
    order = {k: i for i, k in enumerate(evolution.quantities.ORDER)}
    evo.series.sort(key=lambda s: (order.get(s.qkey, 999), s.track_no))
    return evo


def make_ap_evo(spec, series):
    """The AP Test LP: one file has both sides A and B (different tracks). spec: [(idx, file, side, minute, [tracks])]; series: {(track, qkey): {idx: value}}."""
    evo = Evolution(lp_id="ap")
    t0 = datetime.datetime(2026, 12, 1, 10, 0, 0)
    for idx, f, side, mi, tr in spec:
        x = t0 + datetime.timedelta(minutes=mi)
        evo.sessions.append(dict(idx=idx, start=x.strftime("%Y-%m-%d %H:%M:%S"), x=x, side=side, file=f, note="", notes_differ=False, geom=None, n=len(tr), tracks=list(tr)))
    xs = {e["idx"]: e["x"] for e in evo.sessions}
    for (tr, qk), d in series.items():
        s = Series(track_key="ap:%d" % tr, side="", qkey=qk)
        for i, v in sorted(d.items()):
            s.pts.append(Point(x=xs[i], idx=i, v=v))
        evo.series.append(s)
    order = {k: i for i, k in enumerate(evolution.quantities.ORDER)}
    evo.series.sort(key=lambda s: (order.get(s.qkey, 999), s.track_no))
    return evo


# 4 measurements: A (1) is good in the important groups (azimuth, VTA) and bad in the unimportant ones (speed, LP noise); B (2) the opposite; C, D (3, 4) average
BASE = {
    (5, "xtalk_db"): {1: -28.5, 2: -23.25, 3: -26.0, 4: -26.0},          # azimuth: p = (v + 30) / 15
    (9, "imd_am_pct"): {1: 0.4, 2: 1.8, 3: 2.5, 4: 2.5},                  # VTA: p = v / 4
    (10, "wow_pct"): {1: 0.30, 2: 0.05, 3: 0.25, 4: 0.25},               # speed: without thresholds, p = (v − min) / range
    (11, "ecc_pct"): {1: 0.50, 2: 0.10, 3: 0.45, 4: 0.45},               # LP noise: without thresholds
}
# more quantities (the group “tones”), so that it can be judged whether two measurements are identical (at least DUP_MIN_COMMON common values)
EXTRA = {(t, q): {1: 0.5 + 0.01 * t + (0.1 if q == "thdn_pct" else 0.0), 2: 0.6 + 0.01 * t, 3: 0.7, 4: 0.55} for t in (5, 6, 7) for q in ("thd_pct", "thdn_pct")}


def main():
    print("== scoring: deviations from the ideal, group weights")
    evo = make_evo(4, BASE)
    sc = scoring.compute(evo)
    r = {x.idx: x for x in sc.rows}
    check("four rows, all complete, coverage 100 %", len(sc.rows) == 4 and all(x.complete and abs(x.coverage - 1) < 1e-9 for x in sc.rows), [(x.idx, x.coverage) for x in sc.rows])
    check("deviations: crosstalk −28.5 dB → p = 0.1; IMD AM 0.4 % → p = 0.1 (thresholds from the evaluation, ideal −30 dB or 0)",
          abs(r[1].groups["azimut"] - 0.1) < 1e-6 and abs(r[1].groups["vta"] - 0.1) < 1e-6, (r[1].groups,))
    check("without thresholds: the worst value of the history has p = 1, the best 0 (wow, eccentricity)", abs(r[1].groups["rychlost"] - 1.0) < 1e-6 and abs(r[2].groups["rychlost"]) < 1e-6
          and abs(r[1].groups["sum"] - 1.0) < 1e-6 and abs(r[2].groups["sum"]) < 1e-6, (r[1].groups, r[2].groups))
    check("the general score (groups equally): B wins because it is much better in two groups", sc.best("general").idx == 2, [(x.idx, round(x.general, 1)) for x in sc.rows])
    check("the weighted score (azimuth/VTA 1.0 vs speed 0.4 and noise 0.15): A wins", sc.best("weighted").idx == 1, [(x.idx, round(x.weighted, 1)) for x in sc.rows])
    check("the score is 0-100 and higher = better (A has a higher weighted one than B, B a higher general one than A)", all(0 <= x.general <= 100 and 0 <= x.weighted <= 100 for x in sc.rows)
          and r[1].weighted > r[2].weighted and r[2].general > r[1].general)
    check("top(): the order descending, at most n, ties by the measurement number", [x.idx for x in sc.top("weighted", 4)][0] == 1 and len(sc.top("weighted", 2)) == 2)
    check("the best measurement of a group: azimuth → A, speed → B", sc.group_best["azimut"][0].idx == 1 and sc.group_best["rychlost"][0].idx == 2)

    print("== scoring: what is not evaluated")
    s2 = dict(BASE)
    s2[(5, "rms_L")] = {1: -60.0, 2: -40.0, 3: -50.0, 4: -50.0}           # a level in dBFS dependent on the gain
    s2[(5, "peak_dbfs")] = {1: -17.0, 2: -22.0, 3: -17.0, 4: -17.0}      # an informative quantity
    sc2 = scoring.compute(make_evo(4, s2))
    check("rms_L (dBFS, dependent on the gain) and the recording peak (info) do not change the score", all(abs(a.general - b.general) < 1e-9 and abs(a.weighted - b.weighted) < 1e-9
                                                                                           for a, b in zip(sc.rows, sc2.rows)) and sc2.skipped == ["rms_L"], sc2.skipped)
    s3 = dict(BASE)
    s3[(12, "thd_pct")] = {2: 0.1}                                        # measured once, without thresholds? thd has thresholds → it is evaluated
    s3[(12, "bal_spread_db")] = {3: 0.5}                                  # measured once and without thresholds → nothing to compare with, skipped
    sc3 = scoring.compute(make_evo(4, s3))
    check("a series without thresholds with a single point is skipped (nothing is coloured), a series with thresholds is evaluated even with a single point", sc3.n_series == sc.n_series + 1, (sc3.n_series, sc.n_series))
    check("below two measurements: no score", scoring.compute(make_evo(1, {(5, "xtalk_db"): {1: -30.0}})).rows == [])

    print("== scoring: identical measurements")
    s4 = {k: dict(v) for k, v in {**BASE, **EXTRA}.items()}
    for k in s4:
        s4[k][5] = s4[k][1]                                               # 5 and 6 = exact copies of 1
        s4[k][6] = s4[k][1]
    sc4 = scoring.compute(make_evo(6, s4))
    check("the identical measurements 1 = 5 = 6 are found", sc4.dups == [[1, 5, 6]], sc4.dups)
    check("copies are not candidates: a copy is never returned as the “best”, the first measurement stands in for it", sc4.best("weighted").idx == 1 and sc4.row(5).dup_of == 1 and sc4.dup_members(1) == [5, 6]
          and all(x.idx not in (5, 6) for x in sc4.candidates()))
    s5 = {k: dict(v) for k, v in {**BASE, **EXTRA}.items()}
    for k in s5:
        s5[k][5] = s5[k][1] * 1.0001
    sc5 = scoring.compute(make_evo(5, s5))
    check("almost equal (not exactly) measurements are not identical", sc5.dups == [], sc5.dups)
    check("too few common values (< %d) do not confirm identity" % scoring.DUP_MIN_COMMON, scoring.duplicates(make_evo(2, {(5, "xtalk_db"): {1: -30.0, 2: -30.0}, (5, "imd_am_pct"): {1: 1.0, 2: 1.0}})) == [])

    print("== scoring: incomplete measurements do not win by omission")
    s6 = {k: dict(v) for k, v in BASE.items()}
    s6[(5, "xtalk_db")][5] = -35.0                                        # measurement 5 has only one quantity, and that is the ideal one
    sc6 = scoring.compute(make_evo(5, s6))
    r5 = sc6.row(5)
    check("measurement 5 covers only a part of the quantities (coverage < 60 %), it is not a candidate", r5.coverage < 0.6 and not r5.complete and 5 not in [x.idx for x in sc6.candidates()], (r5.coverage, r5.complete))
    check("the unmeasured quantities are replaced with the mean deviation, therefore it has a score close to the average and not 100", r5.general < 100 and r5.weighted < 95, (r5.general, r5.weighted))
    s7 = {k: dict(v) for k, v in BASE.items()}
    s7[(10, "wow_pct")][5] = 0.05
    s7[(5, "xtalk_db")][5] = -30.0
    s7[(9, "imd_am_pct")][5] = 0.0
    sc7 = scoring.compute(make_evo(5, s7))
    check("a measurement without LP noise (one of 4 groups is missing), the others ideal: coverage ~ 3/4 - 0.15 of the weight, it may be a candidate", sc7.row(5).complete and 0.6 < sc7.row(5).coverage < 1.0, sc7.row(5).coverage)

    print("== scoring: the “setup only” score (without speed, eccentricity, LP noise, needle drop and clipped tracks)")
    check("the setup score = a weighted average only of azimuth and VTA: A 90, B 55 (speed and LP noise are not counted)", abs(r[1].setup - 90.0) < 1e-6 and abs(r[2].setup - 55.0) < 1e-6, (r[1].setup, r[2].setup))
    check("the best by the setup is A (generally B wins - better in speed and LP noise)", sc.best("setup").idx == 1 and sc.best("general").idx == 2)
    s_alt = dict(BASE)
    s_alt[(10, "wow_pct")] = {1: 0.05, 2: 0.50, 3: 0.25, 4: 0.25}
    s_alt[(11, "ecc_pct")] = {1: 0.05, 2: 0.60, 3: 0.45, 4: 0.45}
    sc_alt = scoring.compute(make_evo(4, s_alt))
    check("a change of only speed and eccentricity changes the general and the weighted score, but not the “setup only” score", all(abs(a.setup - b.setup) < 1e-9 for a, b in zip(sc.rows, sc_alt.rows))
          and abs(sc_alt.rows[0].weighted - sc.rows[0].weighted) > 1.0, [(a.setup, b.setup) for a, b in zip(sc.rows, sc_alt.rows)])
    s_nd = dict(BASE)
    s_nd[(0, "nd_bounces")] = {1: 0.0, 2: 3.0, 3: 1.0, 4: 1.0}
    sc_nd = scoring.compute(make_evo(4, s_nd))
    check("the needle drop (bounces) does not change the “setup only” score", all(abs(a.setup - b.setup) < 1e-9 for a, b in zip(sc.rows, sc_nd.rows)), [(a.setup, b.setup) for a, b in zip(sc.rows, sc_nd.rows)])
    s_clip = dict(BASE)
    s_clip[(5, "xtalk_db")] = {1: -28.5, 2: -23.25, 3: -10.0, 4: -26.0}                # measurement 3: bad crosstalk (p = 1.33)
    s_clip_off = dict(s_clip)
    s_clip_off[(5, "peak_dbfs")] = {1: -17.0, 2: -17.0, 3: -10.0, 4: -17.0}            # the track is not clipped
    s_clip_on = dict(s_clip)
    s_clip_on[(5, "peak_dbfs")] = {1: -17.0, 2: -17.0, 3: 0.0, 4: -17.0}               # measurement 3: track 5 clipped at 0 dBFS
    c_off, c_on = scoring.compute(make_evo(4, s_clip_off)), scoring.compute(make_evo(4, s_clip_on))
    check("a clipped track is not evaluated in the “setup only” score: the value is replaced with the mean (score ≈ 55, not ≈ 2)", c_off.row(3).setup < 10 and 50 < c_on.row(3).setup < 60, (c_off.row(3).setup, c_on.row(3).setup))
    check("the general and the weighted score are not changed by clipping (only the “setup only” score)", abs(c_off.row(3).general - c_on.row(3).general) < 1e-9 and abs(c_off.row(3).weighted - c_on.row(3).weighted) < 1e-9)
    check("the row remembers the clipped tracks; without clipping the list is empty", c_on.row(3).clipped == [5] and c_off.row(3).clipped == [] and c_on.row(1).clipped == [])
    check("the “setup only” coverage drops (azimuth is missing) and the measurement is not a candidate for the best by the setup, but stays a candidate in the other scores",
          abs(c_on.row(3).setup_coverage - 0.5) < 1e-6 and not c_on.row(3).complete_setup and c_on.row(3).complete and 3 not in [x.idx for x in c_on.candidates("setup")]
          and 3 in [x.idx for x in c_on.candidates("weighted")], (c_on.row(3).setup_coverage, c_on.row(3).complete_setup))
    check("a recording peak just below the threshold (−0.5 dBFS) does not disqualify the track", scoring.compute(make_evo(4, {**s_clip, (5, "peak_dbfs"): {1: -17.0, 2: -17.0, 3: -0.5, 4: -17.0}})).row(3).clipped == [])
    check("a higher score = better also for the setup, 0-100", all(0 <= x.setup <= 100 for x in sc.rows))

    print("== scoring: merging sides A+B of the same recording")
    A, B = "side A (1)", "side B (2)"
    spec = [(1, "ap1.wav", A, 0, [0, 1, 2]), (2, "ap1.wav", B, 0, [0, 11, 12]), (3, "ap2.wav", A, 60, [0, 1, 2]), (4, "ap2.wav", B, 60, [0, 11, 12]),
            (5, "ap3.wav", A, 120, [1, 2]), (6, "ap3.wav", B, 129, [11, 12])]
    ser_ap = {(1, "xtalk_db"): {1: -25.0, 3: -28.0, 5: -22.0}, (2, "imd_am_pct"): {1: 1.0, 3: 0.5, 5: 2.0},
              (11, "thd_pct"): {2: 1.0, 4: 0.5, 6: 3.0}, (12, "thdn_pct"): {2: 1.5, 4: 1.0, 6: 4.0}}
    evo_ap = make_ap_evo(spec, ser_ap)
    check("merge_units: sides A+B from the same file and time are joined (even with a 9 min difference), track 0 (the drop) on both sides does not matter",
          scoring.merge_units(evo_ap) == [[1, 2], [3, 4], [5, 6]], scoring.merge_units(evo_ap))
    sc_ap = scoring.compute(evo_ap)
    check("three rows (not six), marked “1+2”, “3+4”, “5+6”, represented by the last number", [x.label for x in sc_ap.rows] == ["1+2", "3+4", "5+6"] and [x.idx for x in sc_ap.rows] == [2, 4, 6]
          and sc_ap.row(1) is sc_ap.row(2) and sc_ap.label(1) == "1+2", [x.label for x in sc_ap.rows])
    check("the merged measurements have full coverage (side A and B), all are candidates and the best is 3+4",
          all(abs(x.coverage - 1.0) < 1e-9 and x.complete for x in sc_ap.rows) and sc_ap.best("weighted").label == "3+4", [(x.label, x.coverage) for x in sc_ap.rows])
    spec_sep = [(i, "ap%d.wav" % i, A if i % 2 else B, 100 * i, t) for i, t in ((1, [1, 2]), (2, [11, 12]), (3, [1, 2]), (4, [11, 12]), (5, [1, 2]), (6, [11, 12]))]
    sc_sep = scoring.compute(make_ap_evo(spec_sep, ser_ap))
    check("without merging (different files) each side has only a part of the coverage - therefore they are merged", len(sc_sep.rows) == 6 and all(x.coverage < 0.8 for x in sc_sep.rows), [x.coverage for x in sc_sep.rows])
    base_sess = dict(file="f.wav", side=A, tracks=[1, 2], note="", notes_differ=False, geom=None, n=2)

    def mu(*rows):
        e = Evolution(lp_id="ap")
        for idx, kw in rows:
            d = dict(base_sess, idx=idx, **kw)
            x = datetime.datetime(2026, 12, 1, 10, 0) + datetime.timedelta(minutes=d.pop("min", 0))
            d["x"], d["start"] = x, x.strftime("%Y-%m-%d %H:%M:%S")
            e.sessions.append(d)
        return scoring.merge_units(e)
    check("not merged: the same side (a repeated measurement of the same side)", mu((1, {}), (2, dict(tracks=[11, 12]))) == [[1], [2]])
    check("not merged: a different file", mu((1, {}), (2, dict(side=B, tracks=[11, 12], file="g.wav"))) == [[1], [2]])
    check("not merged: the time further than %d min" % scoring.MERGE_MIN, mu((1, {}), (2, dict(side=B, tracks=[11, 12], min=45))) == [[1], [2]])
    check("not merged: a common track (the sides would not be disjoint)", mu((1, {}), (2, dict(side=B, tracks=[2, 3]))) == [[1], [2]])
    check("not merged: the description of the side is missing", mu((1, {}), (2, dict(side="", tracks=[11, 12]))) == [[1], [2]] and mu((1, dict(side="")), (2, dict(side=B, tracks=[11, 12]))) == [[1], [2]])
    check("merged: different sides, the same file, disjoint tracks within the time range", mu((1, {}), (2, dict(side=B, tracks=[11, 12], min=20))) == [[1, 2]])
    check("a third measurement of the same file and side A is not attached to the pair (side A is already taken)", mu((1, {}), (2, dict(side=B, tracks=[11, 12])), (3, dict(tracks=[1, 2], min=5))) == [[1, 2], [3]])
    check("a single measurement without a pair is a group with a single number", scoring.merge_units(make_evo(4, BASE)) == [[1], [2], [3], [4]])
    s_dup2 = {k: dict(v) for k, v in {**ser_ap}.items()}
    spec2 = spec + [(7, "ap4.wav", A, 180, [1, 2]), (8, "ap4.wav", B, 180, [11, 12])]
    for t in (3, 4, 5, 13, 14, 15):                                          # more quantities so that the identity can be judged (≥ DUP_MIN_COMMON common values)
        for q in ("thd_pct", "thdn_pct"):
            ids = (1, 3, 5, 7) if t < 10 else (2, 4, 6, 8)
            s_dup2[(t, q)] = {i: 0.4 + 0.05 * t + 0.3 * n + (0.1 if q == "thdn_pct" else 0.0) for n, i in enumerate(ids)}
    for k in list(s_dup2):
        if k[0] in (1, 2, 3, 4, 5):
            s_dup2[k][7] = s_dup2[k][1]                                       # 7+8 = an exact copy of 1+2
        else:
            s_dup2[k][8] = s_dup2[k][2]
    sc_d = scoring.compute(make_ap_evo(spec2, s_dup2))
    check("identity is judged on the merged measurements: 1+2 = 7+8, the copy is not a candidate and the text has numbers with a plus", sc_d.dups == [[2, 8]] and sc_d.row(8).dup_of == 2 and evolution._dup_txt(sc_d) == "1+2 = 7+8"
          and all(x.label != "7+8" for x in sc_d.candidates()), (sc_d.dups, evolution._dup_txt(sc_d)))
    txt_ap = " ".join(t.get_text() for f in evolution.figures(evo_ap, "order") for t in f.texts)
    check("PDF: the mark “3+4” in the table and in the sentence of the summary, the explanation of merging the sides, the legend to the graph numbers", "Measurement no. 3+4" in txt_ap and "Sides A and B of the same recording" in txt_ap
          and "1+2, 3+4, 5+6" in txt_ap and "75+76" in " ".join(t.get_text() for t in evolution.graph_pages(evo_ap, "order")[0].texts), "")
    gp_ap = evolution.graph_pages(evo_ap, "order")
    ax_ap = gp_ap[0].axes[0]
    check("the score graph: 3 points (not 6), the best marked “no. 3+4”, the numbers at the points are “1+2”…", len(ax_ap.lines[0].get_xdata()) == 3 and any("best no. 3+4" in t.get_text() for t in ax_ap.texts)
          and {"1+2", "3+4", "5+6"} <= {t.get_text() for t in ax_ap.texts}, [t.get_text() for t in ax_ap.texts])
    txt_clip = " ".join(t.get_text() for f in evolution.figures(make_evo(4, s_clip_on), "order") for t in f.texts)
    check("PDF: for a clipped measurement the table states “clipped: track 5”", "clipped: track 5" in txt_clip, "")

    print("== evolution PDF: the summary and the legend of Geom.")
    evo8 = make_evo(6, s4, geom=dict(rot=0.0, slide=0.0, shift=0.0))
    figs = evolution.figures(evo8, "order")
    txt = " ".join(t.get_text() for f in figs for t in f.texts)
    check("the PDF has the heading of the summary, all three summaries, the score table and the group table", "Summary: which measurement was the best" in txt and "1. Closest to the ideal" in txt and "2. Best weighted" in txt
          and "3. Best by the setup only" in txt and "Score of all measurements" in txt and "Best measurement by groups" in txt, "")
    check("a notice about identical measurements (1 = 5 = 6)", "1 = 5 = 6" in txt and "identical to no. 1" in txt)
    check("the legend for Geom. + a warning that the change is zero everywhere (the history does not know the geometry)", "Geom. = the change of geometry" in txt and "the change is zero" in txt)
    evo9 = make_evo(6, s4, geom=dict(rot=0.3, slide=0.0, shift=0.0))
    txt9 = " ".join(t.get_text() for f in evolution.figures(evo9, "order") for t in f.texts)
    check("with a real change of geometry there is no warning about zeros, the legend is there", "the change is zero" not in txt9 and "Geom. = the change of geometry" in txt9)
    txt10 = " ".join(t.get_text() for f in evolution.figures(make_evo(6, s4), "order") for t in f.texts)
    check("without an entered geometry (-) there is no warning about zeros", "the change is zero" not in txt10)
    gp = evolution.graph_pages(evo8, "order")
    ttl = [ax.get_title("left") for f in gp for ax in f.axes]
    htxt = " ".join(t.get_text() for t in gp[0].texts)
    check("at the start of the progress graphs there are three score graphs: closest to the ideal, best weighted and setup only (before the graphs of quantities)",
          ttl[:3] == ["Closest to the ideal (all groups equally)", "Best weighted by importance", "Cartridge and arm setup only"] and "Measurement score over time" in htxt, ttl[:4])
    ax0 = gp[0].axes[0]
    check("the score graph: 6 points in the order of the measurements, the best measurement marked with text", len(ax0.lines[0].get_xdata()) == 6 and any("best no." in t.get_text() for t in ax0.texts), str([t.get_text() for t in ax0.texts]))
    for lab, rev in (("at the right edge", True), ("at the left edge", False)):
        data_ = {k: ({5 - i: v for i, v in d.items()} if rev else dict(d)) for k, d in BASE.items()}
        evo_e = make_evo(4, data_)
        scE = scoring.compute(evo_e)
        fg = evolution.graph_pages(evo_e, "order")[0]
        fg.canvas.draw()
        axw = fg.axes[1]                                              # weighted: the best is A
        ann = [t for t in axw.texts if "best no." in t.get_text()]
        okx = bool(ann) and ann[0].get_window_extent().x1 <= fg.bbox.x1 and ann[0].get_window_extent().x0 >= fg.bbox.x0 and ann[0].get_window_extent().x1 <= axw.get_window_extent().x1 + 40
        check("the label of the best measurement %s of the score graph is not cut off (it stays on the page)" % lab, okx and "score" in ann[0].get_text(), [t.get_text() for t in axw.texts])
    check("the labels are unambiguous: “score” next to the measurement number, the time and the file named", all("(score" in l or "score" in l for l in evolution.summary_lines(evo8)) and "file “" in evolution.summary_lines(evo8)[0]
          and "time " in evolution.summary_lines(evo8)[0])
    check("a single measurement: there is no score graph and it does not crash", all(not ax.get_title("left").startswith("Closest to the ideal")
          for f in evolution.graph_pages(make_evo(1, {(5, "xtalk_db"): {1: -30.0}}), "order") for ax in f.axes))
    check("the score graph also in the time mode (the x axis = time)", evolution.graph_pages(evo8, "time")[0].axes[0].get_title("left").startswith("Closest to the ideal"))
    check("summary_lines: three sentences with the measurement number and the score", len(evolution.summary_lines(evo8)) == 3 and all("score" in l and "/ 100" in l for l in evolution.summary_lines(evo8)))
    check("a single measurement: the summary section does not crash and says at least two are needed", "At least two measurements are needed" in " ".join(t.get_text() for f in evolution.figures(make_evo(1, {(5, "xtalk_db"): {1: -30.0}}), "order") for t in f.texts))

    print("\n%s" % ("ALL OK" if not FAILS else "FAILED: " + ", ".join(FAILS)))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
