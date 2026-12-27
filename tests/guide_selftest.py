"""Test of the setup guide (0.9.0): the map parameter → tracks, the plan “what to measure again”, partial recordings (only the selected tracks),
the Parameter menu in the GUI, recommendations in the report and in the evaluation of a change.

Standalone:  python tests/guide_selftest.py          (data and plans: seconds)
             python tests/guide_selftest.py --e2e    (+ partial recordings from a synthetic LP and the whole run_side_job, ~1-2 min)
             xvfb-run -a python tests/guide_selftest.py --gui   (+ the Parameter menu and the dialog in the GUI)
"""
import os
import sys
import tempfile
import types

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))
os.environ.setdefault("VSA_WORKERS", "1")

from vsa import guide, assess, catalog      # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond:
        FAIL.append(name)


def data_checks():
    print("== data: every reference to a track exists, the roles are valid")
    bad = []
    for p in guide.PARAMS:
        for lp, rels in p.tracks.items():
            for r in rels:
                try:
                    catalog.get_track(lp, r.no)
                except KeyError:
                    bad.append((p.id, lp, r.no))
                if r.role not in (guide.MAIN, guide.CONTROL, guide.INDIRECT, guide.REFERENCE):
                    bad.append((p.id, lp, r.no, r.role))
                if not r.why.strip():
                    bad.append((p.id, lp, r.no, "without a reason"))
    check("all references in PARAMS are valid", not bad, str(bad))
    check("TRACK_PRIMARY refers to existing tracks and parameters",
          all(k[1] in {t.no for t in catalog.get_lp(k[0]).tracks} and all(x in guide.PARAM_BY_ID for x in v) for k, v in guide.TRACK_PRIMARY.items()))
    bad = []
    for k, v in guide.TRACK_PRIMARY.items():
        pl = guide.recheck_after(v[:1], k[0], copies=(k[0] == "ortofon" and k[1] in guide.ORT_COPY.values()))
        if k[1] not in [i.no for i in pl.items]:
            bad.append((k, v[0], [i.no for i in pl.items]))
    check("TRACK_PRIMARY: the plan of the first parameter of a track contains that track (after an adjustment it is measured again too)", not bad, str(bad))
    check("COUPLING refers to valid parameters", all(a in guide.PARAM_BY_ID and all(b in guide.PARAM_BY_ID for b, _ in v) for a, v in guide.COUPLING.items()))
    grp_to_params = {"azimut": {"azimut"}, "vta": {"vta"}, "odozva": {"zataz", "rezonancia"}, "sledovanie": {"vtf", "antiskate"}}
    miss = [(t, g) for t, gs in assess.COUPLED.items() for g in gs if not (grp_to_params.get(g, set()) & {c for c, _ in guide.COUPLING.get(t, [])})]
    check("the couplings in guide.COUPLING include all couplings from assess.COUPLED", not miss, str(miss))
    check("the order of tuning contains only known parameters and corresponds to the order in assess",
          all(p in guide.PARAM_BY_ID for p in guide.TUNING_ORDER) and guide.TUNING_ORDER == ["geometria", "vtf", "antiskate", "vta", "azimut"])
    for lp in ("ap", "ortofon"):
        miss = [p.id for p in guide.PARAMS if not guide.tracks_for(p.id, lp) and not guide.note_for(p.id, lp)]
        check("%s: a parameter without tracks has an explanation" % lp, not miss, str(miss))
    check("AP covers all parameters", all(guide.covered(p.id, "ap") for p in guide.PARAMS))
    check("Ortofon does not measure the geometry, the arm resonance or rumble (and says so)",
          not any(guide.covered(x, "ortofon") for x in ("geometria", "rezonancia", "rumble")) and all(guide.note_for(x, "ortofon") for x in ("geometria", "rezonancia", "rumble")))
    check("Ortofon: VTA only indirectly (there is no IMD track)", not any(r.role == guide.MAIN for _, r in guide.tracks_for("vta", "ortofon")) and guide.covered("vta", "ortofon"))

    print("== the track lengths correspond to the generator of the ideal LP")
    from vsa import synth
    d = {}
    for s in synth.build_plan("ap") + synth.build_plan("ortofon"):
        if s.kind == "track":
            d[(s.lp, s.no)] = s.dur
    bad = [(k, v, guide._track_sec(*k)) for k, v in d.items() if abs(guide._track_sec(*k) - v) > 1.0]
    check("the track durations in guide.py = the durations in synth.py (±1 s)", not bad, str(bad[:4]))
    check("the estimate of the whole LP (AP) is 18-23 min, Ortofon 8-11 min", 18 * 60 <= guide._full_sec("ap") <= 23 * 60 and 8 * 60 <= guide._full_sec("ortofon") <= 11 * 60,
          "%d / %d s" % (guide._full_sec("ap"), guide._full_sec("ortofon")))


def plan_checks():
    print("== the plan after a change: AP")
    nos = lambda pl, role=None: [i.no for i in pl.items if role is None or i.role == role]    # noqa: E731
    pl = guide.recheck_after(["vta"], "ap")
    check("VTA: main Track 9", nos(pl, guide.MAIN) == [9], str(nos(pl, guide.MAIN)))
    check("VTA: check of the azimuth (Track 2 and 3) - the coupling", {2, 3} <= set(nos(pl, guide.CONTROL)), str(nos(pl)))
    check("VTA: not the whole LP (less than 1/2 of the time)", pl.sec < 0.5 * pl.full_sec, "%.0f / %.0f" % (pl.sec, pl.full_sec))
    pl = guide.recheck_after(["azimut"], "ap")
    check("azimuth: main Track 2 and 3, check Track 9 (the coupling to VTA) and 14", nos(pl, guide.MAIN) == [2, 3] and {9, 14} <= set(nos(pl, guide.CONTROL)), str(nos(pl)))
    pl = guide.recheck_after(["zataz"], "ap")
    check("load: Track 5 + 6 and the mandatory reference Track 4", nos(pl) == [4, 5, 6] and nos(pl, guide.REFERENCE) == [4], str(nos(pl)))
    check("load: the time is a few minutes (not 20)", pl.sec < 150, "%d s" % pl.sec)
    pl = guide.recheck_after(["riaa"], "ap")
    check("RIAA: Track 8 brings the mandatory reference Track 1 (already in the plan) and Track 5 the reference Track 4", {1, 4, 5, 8} <= set(nos(pl)) and 4 in nos(pl, guide.REFERENCE))
    pl = guide.recheck_after(["antiskate"], "ap")
    check("anti-skating: Track 11 main, check of the azimuth (2,3) and 14", nos(pl, guide.MAIN) == [11] and {2, 3, 14} <= set(nos(pl, guide.CONTROL)), str(nos(pl)))
    check("the plan is grouped by sides (A: 2,3; B: 11,14)", {s: [i.no for i in v] for s, v in pl.by_side().items()} == {"A": [2, 3], "B": [11, 14]},
          str({s: [i.no for i in v] for s, v in pl.by_side().items()}))
    pl = guide.recheck_after(["vtf"], "ap")
    check("tracking force: Track 11 main; check of the response (6), the resonance (15) and IMD/VTA (9) - couplings", nos(pl, guide.MAIN) == [11] and {6, 9, 15} <= set(nos(pl, guide.CONTROL)), str(nos(pl)))
    pl = guide.recheck_after(["geometria"], "ap")
    check("geometry: Track 9 main, check of tracking (11) and azimuth (2, 3)", nos(pl, guide.MAIN) == [9] and {11, 2, 3} <= set(nos(pl, guide.CONTROL)), str(nos(pl)))
    pl = guide.recheck_after(["vta", "azimut"], "ap")
    check("several parameters: the tracks are not duplicated and the main role prevails", len(nos(pl)) == len(set(nos(pl))) and nos(pl, guide.MAIN) == [2, 3, 9], str(nos(pl)))
    pl = guide.recheck_after(["azimut"], "ap", include_control=False)
    check("without check tracks: only Track 2 and 3", nos(pl) == [2, 3])
    pl = guide.recheck_after(["vta", "nezname"], "ap")
    check("an unknown parameter is ignored", pl.params == ["vta"])
    check("the tags from assess.TAGS are accepted (azimut, vta, vtf, antiskate, geometria, zataz)", all(guide.tag_to_param(t) for t in assess.TAGS))

    print("== the plan after a change: Ortofon")
    pl = guide.recheck_after(["azimut"], "ortofon")
    check("azimuth: Track 5 + 6 main (not 7, 8)", nos(pl, guide.MAIN) == [5, 6], str(nos(pl)))
    pl = guide.recheck_after(["zataz"], "ortofon")
    check("load: sweeps 1, 2 + square wave 15 (not 3, 4)", nos(pl) == [1, 2, 15], str(nos(pl)))
    pl = guide.recheck_after(["zataz"], "ortofon", copies=True)
    check("load with copies: sweeps 3, 4 + square wave 15", nos(pl) == [3, 4, 15], str(nos(pl)))
    pl = guide.recheck_after(["azimut"], "ortofon", copies=True)
    check("azimuth with copies: Track 7 + 8 main (and check sweeps 3, 4)", nos(pl, guide.MAIN) == [7, 8] and {3, 4} <= set(nos(pl, guide.CONTROL)), str(nos(pl)))
    check("the copies do not apply to AP", nos(guide.recheck_after(["azimut"], "ap", copies=True)) == [2, 3, 9, 14])
    pl = guide.recheck_after(["geometria"], "ortofon")
    check("geometry: no main track and an explanation that Ortofon has no IMD", not nos(pl, guide.MAIN) and pl.skipped and "IMD" in pl.skipped[0][1], str(pl.skipped))
    check("geometry: the short text says so (not “measure again”)", "does not measure" in pl.short(), pl.short())
    pl = guide.recheck_after(["vta"], "ortofon")
    check("VTA: only indirect tracks + a note about AP Track 9", not nos(pl, guide.MAIN) and nos(pl, guide.INDIRECT) and any("Track 9" in t for _, t in pl.skipped), str(pl.skipped))
    # tracking: the threshold
    pl = guide.recheck_after(["vtf"], "ortofon")
    check("tracking force without a history: all 6 tracking levels", nos(pl, guide.MAIN) == [9, 10, 11, 12, 13, 14], str(nos(pl)))
    H = [{"track": "ortofon:%d" % n, "ts": "2026-11-30 10:00:00", "key": {"bad_frac_pct": b}} for n, b in ((9, 0), (10, 0), (11, 1), (12, 40), (13, 60), (14, 80))]
    pl = guide.recheck_after(["vtf"], "ortofon", history=H)
    check("tracking force with a history: only the threshold levels (11 handled, 12 not)", nos(pl, guide.MAIN) == [11, 12] and pl.refined, str(nos(pl)))
    H2 = [dict(h, key={"bad_frac_pct": 0.5}) for h in H]
    pl = guide.recheck_after(["vtf"], "ortofon", history=H2)
    check("all handled: the highest level is enough (14)", nos(pl, guide.MAIN) == [14], str(nos(pl)))
    H3 = [dict(h, ts="2026-11-30 10:00:00") for h in H] + [{"track": "ortofon:12", "ts": "2026-12-01 10:00:00", "key": {"bad_frac_pct": 0.1}},
                                                          {"track": "ortofon:13", "ts": "2026-12-01 10:00:00", "key": {"bad_frac_pct": 0.1}}]
    check("the last measurement of every track is taken", guide.refine_tracking(H3, "ortofon") == (13, 14), str(guide.refine_tracking(H3, "ortofon")))
    pl = guide.recheck_after(["antiskate"], "ortofon", focus={12, 11})
    check("focus: the failed track and lower (without a history)", nos(pl, guide.MAIN) == [12], str(nos(pl)))   # anti-skating has the main 12-14 ∩ {11, 12}

    print("== time and text")
    pl = guide.recheck_after(["vta"], "ap")
    check("the short sentence contains the track, the check tracks and the time", "Track 9" in pl.short() and "check" in pl.short() and "min" in pl.short(), pl.short())
    check("the detailed plan lists the sides and the reasons", any(l.startswith("Side A") for l in pl.lines()) and any("[main]" in l for l in pl.lines()))
    t = guide.param_menu_text("azimut", "ap")
    check("text for the menu: description, tracks, couplings, the order of tuning", all(x in t for x in ("Track 2", "Track 14", "Changing this parameter also influences", "Recommended tuning order")), t[:80])

    print("== support for the track report and the summary")
    check("hint for Track 9: VTA + check 2, 3", "Track 9" in guide.track_hints("ap", 9)[0] and "Track 1, 2, 3" in guide.track_hints("ap", 9)[0], str(guide.track_hints("ap", 9)))
    check("hint for Ortofon 12 (tracking): only the threshold", "Tracks 11, 12" in guide.track_hints("ortofon", 12, focus={12, 11})[0], str(guide.track_hints("ortofon", 12, focus={12, 11})))
    R = lambda lp, no, lv, acts=(): types.SimpleNamespace(track=catalog.get_track(lp, no), findings=[types.SimpleNamespace(level=lv, text="x")], actions=list(acts))  # noqa: E731
    check("recheck_for_result: without an intervention and without a warning nothing", guide.recheck_for_result(R("ap", 9, "ok")) == [])
    check("recheck_for_result: with a warning it recommends", len(guide.recheck_for_result(R("ap", 9, "warn"))) == 1)
    check("recheck_for_result: Ortofon tracking 12 → only 11 and 12", "Tracks 11, 12" in guide.recheck_for_result(R("ortofon", 12, "bad"))[0], str(guide.recheck_for_result(R("ortofon", 12, "bad"))))
    E = lambda lp, no, lv: types.SimpleNamespace(status="ok", track=catalog.get_track(lp, no), result=R(lp, no, lv))   # noqa: E731
    pp = guide.problem_params([E("ap", 9, "warn"), E("ap", 2, "bad"), E("ap", 3, "ok"), E("ap", 10, "warn")])
    check("problem_params: the order of tuning (VTA before azimuth), speed at the end", [p for p, _ in pp] == ["vta", "azimut", "rychlost"] and dict(pp)["azimut"] == [2], str(pp))

    print("== the evaluation of a change brings “what to measure again”")
    from vsa import quantities as Q, cmptable
    prev = dict(xtalk_db=-14.0, azim_deg_abs=2.4, azim_diff_db=10.0, imd_pct=3.0, imd_am_pct=2.5, thd_pct=0.4)
    cur = dict(xtalk_db=-24.0, azim_deg_abs=0.8, azim_diff_db=2.0, imd_pct=3.0, imd_am_pct=2.5, thd_pct=0.4)
    blocks = [cmptable.block_from("Track 2", Q.compare_rows(cur, prev), "test")]
    r = assess.evaluate(blocks, ["azimut"], ["entered"], lp_id="ap")
    check("recheck contains the plan for the azimuth (Tracks 2, 3 + check 9)", r["recheck"] and "Tracks 2, 3" in r["recheck"][0] and "9" in r["recheck"][0], str(r["recheck"]))
    check("the text of the evaluation contains “What to measure again”", "What to measure again" in assess.text(r))
    r0 = assess.evaluate(blocks, ["azimut"], ["entered"])
    check("without an LP the recommendation is not given (backward compatibility)", r0["recheck"] == [])
    from vsa.report import Flow
    fl = Flow(running="t")
    assess.add_section(fl, r)
    check("the PDF section is rendered", len(fl.figs) >= 1)

    print("== writing the list of tracks")
    check("“4, 5” → [4, 5]; “11-12; 14” → [11, 12, 14]; empty → None", guide.parse_tracks("4, 5", "ap") == [4, 5] and guide.parse_tracks("11-12; 14", "ap") == [11, 12, 14] and guide.parse_tracks("  ", "ap") is None)
    for bad in ("x", "99", "4,,a"):
        try:
            guide.parse_tracks(bad, "ap")
            ok = False
        except ValueError:
            ok = True
        check("an invalid entry “%s” raises ValueError" % bad, ok)
    check("Ortofon: track 16 does not exist", _raises(lambda: guide.parse_tracks("16", "ortofon")))


def _raises(f):
    try:
        f()
    except ValueError:
        return True
    return False


def e2e_checks():
    print("== partial recordings: only the selected tracks from a synthetic LP (with the field “only tracks” they are assigned correctly)")
    from vsa import synth, sides
    from vsa.audioio import AudioSource
    import numpy as np
    import soundfile as sf
    d = tempfile.mkdtemp(prefix="vsa_part_")
    fulls = {}
    for lp in ("ap", "ortofon"):
        fulls[lp] = os.path.join(d, "full_%s.wav" % lp)
        synth.synth_lp(lp, fulls[lp], fs=44100, bits=16, labels=False)
    cache = {}

    def subset(lp, nos, gap_s=4.0):
        if lp not in cache:
            cache[lp] = sf.read(fulls[lp], dtype="float32")
        x, sr = cache[lp]
        rng = np.random.default_rng(5)
        parts = [1e-5 * rng.standard_normal((int(5 * sr), 2)).astype(np.float32)]
        for s in synth.build_plan(lp):
            if s.kind == "track" and s.no in nos and ((lp == "ortofon") or ((s.no <= 10) == (min(nos) <= 10))):
                parts.append(x[int(s.t0 * sr): int(s.t1 * sr)])
                parts.append(1e-5 * rng.standard_normal((int(gap_s * sr), 2)).astype(np.float32))
        p = os.path.join(d, "%s_%s.wav" % (lp, "_".join(map(str, sorted(nos)))))
        sf.write(p, np.concatenate(parts), sr, subtype="PCM_16")
        return p
    cases = [("ap", {4, 5}, "A"), ("ap", {2, 3, 9}, "A"), ("ap", {11, 14}, "B"), ("ortofon", {5, 6}, "A"), ("ortofon", {1, 11, 12}, "A"), ("ortofon", {1, 2, 15}, "A")]
    for lp, nos, side in cases:
        p = subset(lp, nos)
        det = sides.detect_side(AudioSource(p), lp, [side], only=nos)
        found = sorted(m.ex["no"] for m in det["matches"] if m.seg is not None)
        check("%s: a recording with tracks %s → found %s" % (lp, sorted(nos), found), found == sorted(nos))
    try:
        sides.detect_side(AudioSource(subset("ap", {11, 14})), "ap", ["A"], only={11, 14})
        ok = False
    except sides.DetectionError as e:
        ok = "do not belong" in str(e)
    check("tracks entered from the other side than the selected one → a readable error", ok)

    print("== the whole run_side_job with the field “only tracks” (AP side A: 2, 3, 9) + history")
    from vsa import history
    from vsa.model import Setup
    from vsa.sidejob import run_side_job
    p = subset("ap", {2, 3, 9})
    st = Setup(arm_eff_mass_g=12, cart_mass_g=6, compliance_cu=25, cart_type="MM", vtf_rec_g=1.8)
    run = run_side_job([(p, ["A"])], "ap", st, os.path.join(d, "part.pdf"), record_history=True, only=[2, 3, 9])
    ok_no = sorted(e.track.no for e in run.entries if e.status == "ok")
    check("exactly tracks 2, 3, 9 were analysed", ok_no == [2, 3, 9], str(ok_no))
    check("it does not ask about the missing tracks (no “not found” in the messages)", not any("not found" in m[1] for m in run.messages), str(run.messages[:3]))
    recs = history.load()
    check("history: the records under the right track numbers", sorted({r["track"] for r in recs}) == ["ap:2", "ap:3", "ap:9"], str(sorted({r["track"] for r in recs})))
    check("the PDF was created", os.path.getsize(os.path.join(d, "part.pdf")) > 10000)


def gui_checks():
    print("== GUI: the Parameter menu, going to a track, the plan, the field “only tracks”")
    from tkinter import messagebox
    import vsa.gui as G
    messagebox.showinfo = lambda *a, **k: None
    messagebox.showerror = lambda *a, **k: print("   showerror:", a)
    app = G.App()
    app.update()
    m = app.m_param
    labels = [m.entrycget(i, "label") for i in range(m.index("end") + 1) if m.type(i) in ("cascade", "command", "radiobutton")]
    check("the Parameter menu contains all parameters", all(any(p.short in l for l in labels) for p in guide.PARAMS), str(labels[:4]))
    azi = next(i for i in range(m.index("end") + 1) if m.type(i) == "cascade" and "Azimuth" in m.entrycget(i, "label"))
    sm = m.nametowidget(m.entrycget(azi, "menu"))
    items = [sm.entrycget(i, "label") for i in range(sm.index("end") + 1) if sm.type(i) == "command"]
    check("submenu Azimuth: Track 2, 3, 14, 9", [bool(any("Track %d" % n in l for l in items)) for n in (2, 3, 14, 9)] == [True] * 4, str(items))
    # going to a track
    ok = app.goto_track("ap", 14, ctx=("azimut", guide.tracks_for("azimut", "ap")[2][1]))
    app.update()
    cur = app.current()
    check("goto_track selects Track 14 and expands side B", ok and cur[0] == "track" and cur[1].no == 14, str(cur))
    txt = app.txt.get("1.0", "end")
    check("the description of the track states from which parameter we went to it", "Parameter ▸ Azimuth" in txt and "Which parameter" in txt, txt[:200])
    app.tree.selection_set(next(i for i, n in app.nodes.items() if n[0] == "track" and n[1].no == 2 and n[1].lp == "ap"))
    app.update()
    check("after the selection changes, the context from the menu disappears", "Parameter ▸ Azimuth" not in app.txt.get("1.0", "end"))
    # the LP follows the selection
    app.goto_track("ortofon", 5)
    app.update()
    check("the menu follows the LP selected on the left (Ortofon)", app.guide_lp.get() == "ortofon")
    m = app.m_param
    azi = next(i for i in range(m.index("end") + 1) if m.type(i) == "cascade" and "Azimuth" in m.entrycget(i, "label"))
    sm = m.nametowidget(m.entrycget(azi, "menu"))
    items = [sm.entrycget(i, "label") for i in range(sm.index("end") + 1) if sm.type(i) == "command"]
    check("the Azimuth submenu for Ortofon: Track 5 and 6", any("Track 5" in l for l in items) and any("Track 6" in l for l in items) and not any("Track 14" in l for l in items), str(items))
    # dialog + plan
    from vsa.guidegui import GuideDialog
    app.open_guide("vta")
    app.update()
    dlg = next(w for w in app.winfo_children() if isinstance(w, GuideDialog))
    check("the dialog opened with the parameter VTA", dlg._cur == "vta" and "VTA" in dlg.txt.get("1.0", "end"))
    dlg.lp_var.set(catalog.get_lp("ap").name)
    dlg._refresh()
    dlg.chk["azimut"].set(True)
    dlg._plan()
    pt = dlg.plan_txt.get("1.0", "end")
    check("the plan in the dialog: Track 2, 3 (azimuth) + check 9", "Track 2" in pt and "Track 3" in pt and "Track 9" in pt, pt[:200])
    dlg._use()
    app.update()
    check("“Use in the analysis” fills the field of tracks and selects the LP", app.only_var.get() == "2, 3, 9, 14" and app.current()[0] == "lp", app.only_var.get())
    check("the status line explains which button to use", "Side" in app.status.get(), app.status.get())
    dlg.destroy()
    app.destroy()


if __name__ == "__main__":
    data_checks()
    plan_checks()
    if "--e2e" in sys.argv:
        e2e_checks()
    if "--gui" in sys.argv:
        gui_checks()
    print("\nDONE: %s" % ("ALL OK" if not FAIL else "FAILURES: %d - %s" % (len(FAIL), "; ".join(FAIL))))
    sys.exit(1 if FAIL else 0)
