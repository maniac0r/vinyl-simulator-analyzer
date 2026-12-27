"""The trace of signal edits before the analysis (since 0.9.2): the analyzers record what they did with the recording; the report shows it (a section, badges at the graphs,
grey bands in the waveform and band lines in the spectrogram); the edits are saved into the session.

Usage:  python tests/edits_selftest.py
"""
import os
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))
os.environ.setdefault("VSA_WORKERS", "1")

import numpy as np                      # noqa: E402
import make_test_wavs as gen            # noqa: E402
from vsa import edits, session, synth   # noqa: E402
from vsa.catalog import get_track      # noqa: E402
from vsa.core import run_analysis      # noqa: E402
from vsa.model import Audio, Edit, Setup    # noqa: E402
from vsa.report import build_report, save_pdf   # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail))
    if not cond:
        FAILS.append(name)


def kinds(res):
    return [e.kind for e in res.edits]


def pdf_text(figs, tmp, name="t.pdf"):
    from pypdf import PdfReader
    p = os.path.join(tmp, name)
    save_pdf(figs, p)
    return "\n".join((pg.extract_text() or "") for pg in PdfReader(p).pages)


def main():
    tmp = tempfile.mkdtemp(prefix="vsa_ed_")
    st = Setup(arm_eff_mass_g=12, cart_mass_g=6, hardware_mass_g=1, compliance_cu=25, cart_type="MM", vtf_rec_g=1.8)
    fs = 96000

    print("\n== Signal edits: helper functions")
    check("Edit and (de)serialisation", edits.from_dict(edits.to_dict(Edit("band", "band", "text", [(1.0, 2.0)], (60.0, 5000.0)))) == Edit("band", "band", "text", [(1.0, 2.0)], (60.0, 5000.0)))
    a = Audio(x=np.zeros((fs * 10, 2), np.float32), fs=fs, bits=24, path="x.wav", fmt="PCM")
    from vsa.model import Result
    r = Result(track=get_track("ap", 1), audio=a, window=(1.0, 9.0))
    w = edits.window_edit(r)
    check("window 1-9 s of 10 s: the edges are omitted (0-1 s, 9-10 s)", w is not None and len(w.spans) == 2 and abs(w.spans[0][1] - 1.0) < 1e-9 and abs(w.spans[1][0] - 9.0) < 1e-9)
    r.window = (0.0, 10.0)
    check("window = the whole cut: no window edit", edits.window_edit(r) is None)
    check("without edits the badge is empty, ‘raw’ for the waveform", edits.badge_text(r) == "" and edits.badge_text(r, raw=True) == "raw signal")
    r.edit("band", "band 60-5000 Hz", "t")
    r.edit("subtract", "without noise", "t")
    r.edit("smooth", "median", "t")
    r.edit("mask", "teeth", "t")
    check("badge: at most 3 names and “…”", edits.badge_text(r) == "processed: band 60-5000 Hz · without noise · median …", edits.badge_text(r))

    print("\n== Signal edits: 1 kHz tone (AP 1) - band ±10 %, THD without groove noise, edges omitted")
    x = gen.gen_tone(fs, dur=12, gL=0.30, gR=0.285)
    p = os.path.join(tmp, "tone.wav")
    gen.write_wav24(p, x.astype(np.float32), fs)
    res = run_analysis(p, get_track("ap", 1), st, record_history=False)
    check("tone: edits band + subtract", "band" in kinds(res) and "subtract" in kinds(res), str(kinds(res)))
    b = next(e for e in res.edits if e.kind == "band")
    check("band around the tone 900-1100 Hz", b.band is not None and abs(b.band[0] - 900.0) < 15 and abs(b.band[1] - 1100.0) < 15, str(b.band))
    figs = build_report(res, st)
    txt = pdf_text(figs, tmp)
    check("the report has the section “Signal adjustments before the analysis”", "Signal adjustments before the analysis" in txt)
    check("report: the badge “processed:” at the analysis graphs and “raw signal” at the waveform", "processed:" in txt and "raw signal" in txt)
    check("report: the sentence about the band around the tone", "±10" in txt.replace("\n", " "))
    wave = next(f for f in figs if any("Signal waveform" in ax.get_title(loc="left") for ax in f.axes))
    ax0 = next(ax for ax in wave.axes if "Signal waveform" in ax.get_title(loc="left"))
    check("waveform graph: a green band of the analysed section + grey omitted edges", len(ax0.patches) >= 2, str(len(ax0.patches)))

    print("\n== Signal edits: session (saving and loading)")
    d = session.result_to_dict(res)
    back = session.result_from_dict(d, res.track)
    check("the edits are saved and loaded", [(e.kind, e.label, e.text) for e in back.edits] == [(e.kind, e.label, e.text) for e in res.edits] and len(back.edits) >= 2)
    old = dict(d)
    old.pop("edits", None)
    check("an older session without edits loads (an empty list)", session.result_from_dict(old, res.track).edits == [])

    print("\n== Signal edits: anti-skating / tracking - band 60-5000 Hz and frame smoothing")
    xa = gen.gen_antiskate(fs)
    pa = os.path.join(tmp, "as.wav")
    gen.write_wav24(pa, xa.astype(np.float32), fs)
    ra = run_analysis(pa, get_track("ap", 11), st, record_history=False)
    ba = [e for e in ra.edits if e.kind == "band"]
    check("anti-skating: band 60-5000 Hz", ba and ba[0].band == (60.0, 5000.0), str(kinds(ra)))
    check("anti-skating: frame smoothing", "smooth" in kinds(ra))

    print("\n== Signal edits: square wave - oversampling and inverted polarity")
    xs = gen.gen_square(delayR_us=0.0, fs=192000, dur=6, duty=0.7, Q=4.0)
    ps = os.path.join(tmp, "sq.wav")
    gen.write_wav24(ps, xs.astype(np.float32), 192000)
    rs = run_analysis(ps, get_track("ortofon", 15), st, record_history=False)
    check("square wave: oversampling ×4, without inversion", "resample" in kinds(rs) and "flip" not in kinds(rs), str(kinds(rs)))
    xi = xs.copy()
    xi[:, 1] = -xi[:, 1]
    pi = os.path.join(tmp, "sq_inv.wav")
    gen.write_wav24(pi, xi.astype(np.float32), 192000)
    ri = run_analysis(pi, get_track("ortofon", 15), st, record_history=False)
    check("square wave with inverted R: the edit ‘flip’", "flip" in kinds(ri), str(kinds(ri)))

    print("\n== Signal edits: needle drop - band < 40 Hz and the omitted transient")
    n = int(8 * fs)
    xd = np.random.default_rng(3).normal(0, 1.5e-4, (n, 2)) + synth.drop_signal(fs, 0, n, 2.0, f0=9.0, zeta=0.11)
    pd_ = os.path.join(tmp, "drop.wav")
    gen.write_wav24(pd_, xd.astype(np.float32), fs)
    rd = run_analysis(pd_, get_track("ortofon", 0), st, record_history=False)
    sk = [e for e in rd.edits if e.kind == "skip"]
    check("drop: band < 40 Hz and skip right after the impact", "band" in kinds(rd) and sk and sk[0].spans and abs(sk[0].spans[0][0] - 2.0) < 0.05, str(kinds(rd)))

    print("\n== Signal edits: 45 rpm")
    st45 = Setup(arm_eff_mass_g=12, cart_mass_g=6, hardware_mass_g=1, compliance_cu=25, cart_type="MM", vtf_rec_g=1.8, rpm=45.0)
    x45 = gen.gen_tone(fs, dur=12, f0=1350, gL=0.30, gR=0.285)
    p45 = os.path.join(tmp, "tone45.wav")
    gen.write_wav24(p45, x45.astype(np.float32), fs)
    r45 = run_analysis(p45, get_track("ap", 1), st45, record_history=False)
    check("45 rpm: the edit ‘stretch’ (time stretched, level adjusted)", "stretch" in kinds(r45), str(kinds(r45)))

    print("\n== Signal edits: sweep - smoothing 1/6 oct.; silent groove - bands")
    xw = gen.gen_sweep(fs, 1000, 20000, 20, H=gen.hf_peak, gain=0.03)
    pw = os.path.join(tmp, "sw.wav")
    gen.write_wav24(pw, xw.astype(np.float32), fs)
    rw = run_analysis(pw, get_track("ap", 6), st, record_history=False)
    check("sweep: 1/6 oct. smoothing", "smooth" in kinds(rw), str(kinds(rw)))
    xg = gen.gen_silent(fs, dur=30)
    pg = os.path.join(tmp, "sil.wav")
    gen.write_wav24(pg, xg.astype(np.float32), fs)
    rg = run_analysis(pg, get_track("ap", 16), st, record_history=False)
    check("silent groove: band 20 Hz - 1.9 kHz, the hum is not filtered out (only marked)", "band" in kinds(rg) and any("not filtered out" in e.text.lower() for e in rg.edits), str(kinds(rg)))

    print("\n%s" % ("ALL OK" if not FAILS else "FAILURES: %s" % FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
