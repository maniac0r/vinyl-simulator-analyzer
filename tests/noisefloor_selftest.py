"""Noise and hum from the silence before the needle drop (since 0.9.5): the measurement accuracy on synthetic signals with a KNOWN level of hum and noise,
the selection of a quiet section, the integration into the needle drop analysis (metrics, history keys, graphs, badges, session).

Usage:  python tests/noisefloor_selftest.py
It is called from run_selftest.py as a separate process.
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
from vsa import noisefloor as nf, synth, session   # noqa: E402
from vsa.catalog import get_track       # noqa: E402
from vsa.core import run_analysis       # noqa: E402
from vsa.model import Setup             # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail))
    if not cond:
        FAILS.append(name)


def tone(fs, n, f, dbfs, ph=0.3):
    """A sinusoid with the given RMS level [dBFS]."""
    t = np.arange(n) / fs
    return np.sqrt(2.0) * 10 ** (dbfs / 20.0) * np.sin(2 * np.pi * f * t + ph)


def white(fs, n, band_dbfs, seed=1, band=(20.0, 20000.0)):
    """White noise whose RMS in the band `band` is `band_dbfs` (the rest of the spectrum above the band has the same density)."""
    rng = np.random.default_rng(seed)
    sig = 10 ** (band_dbfs / 20.0) * np.sqrt((fs / 2.0) / (band[1] - band[0]))
    return rng.normal(0.0, sig, (n, 2))


def a_expected(band_dbfs, fs):
    """The A-weighted level of white noise with the RMS in the band 20 Hz-20 kHz = band_dbfs (numerical integration of the density)."""
    f = np.linspace(20.0, 20000.0, 200000)
    w = 10 ** (nf.a_weight_db(f) / 10.0)
    return band_dbfs + 10.0 * np.log10(np.mean(w))


def main():
    fs = 96000
    n = int(5.0 * fs)

    print("\n== Accuracy: white noise + 50 Hz hum and harmonics with a known level")
    x = white(fs, n, -80.0, seed=1)
    x[:, 0] += tone(fs, n, 50.0, -87.0) + tone(fs, n, 100.0, -90.0) + tone(fs, n, 150.0, -95.0, ph=1.1)
    x[:, 1] += tone(fs, n, 50.0, -84.0) + tone(fs, n, 100.0, -92.0)
    m = nf.measure(x, fs, 50.0)
    h = m["hum"]
    ks = {c["k"]: c for c in h["comps"]}
    check("hum found, the fundamental frequency 50.0 Hz", h["detected"] and abs(h["f_mains"] - 50.0) < 0.05, "%.3f Hz" % h["f_mains"])
    check("50 Hz L = −87 dBFS (±0.5 dB)", 1 in ks and abs(ks[1]["lev_db"][0] + 87.0) < 0.5, str(ks.get(1, {}).get("lev_db")))
    check("50 Hz R = −84 dBFS (±0.5 dB)", 1 in ks and abs(ks[1]["lev_db"][1] + 84.0) < 0.5)
    check("100 Hz L = −90, R = −92 dBFS (±0.5 dB)", 2 in ks and abs(ks[2]["lev_db"][0] + 90.0) < 0.5 and abs(ks[2]["lev_db"][1] + 92.0) < 0.5)
    check("150 Hz only in L (−95 dBFS), not in R", 3 in ks and ks[3]["present"][0] and not ks[3]["present"][1] and abs(ks[3]["lev_db"][0] + 95.0) < 0.8)
    exp_L = 10 * np.log10(10 ** (-87 / 10) + 10 ** (-90 / 10) + 10 ** (-95 / 10))
    exp_R = 10 * np.log10(10 ** (-84 / 10) + 10 ** (-92 / 10))
    check("the sum of the hum L/R", abs(h["total_db"][0] - exp_L) < 0.5 and abs(h["total_db"][1] - exp_R) < 0.5, "%s vs %.1f / %.1f" % (["%.1f" % v for v in h["total_db"]], exp_L, exp_R))
    check("noise without hum = −80 dBFS (±0.4 dB) in both channels", all(abs(v + 80.0) < 0.4 for v in m["res_db"]), str(["%.2f" % v for v in m["res_db"]]))
    tot_exp = 10 * np.log10(10 ** (-80 / 10) + 10 ** (exp_L / 10))
    check("the total noise includes the hum (L)", abs(m["tot_db"][0] - tot_exp) < 0.4, "%.2f vs %.2f" % (m["tot_db"][0], tot_exp))
    ae = a_expected(-80.0, fs)
    check("the A-weighted noise without hum corresponds to the theory (±0.5 dB)", all(abs(v - ae) < 0.5 for v in m["resa_db"]), "%s vs %.2f" % (["%.2f" % v for v in m["resa_db"]], ae))
    check("no false tonal lines with pure noise and hum", not m["tones"], str(m["tones"]))

    print("\n== Mains deviation (49.8 Hz) and a 60 Hz mains")
    x2 = white(fs, n, -78.0, seed=2)
    x2 += (tone(fs, n, 49.8, -86.0) + tone(fs, n, 99.6, -88.0) + tone(fs, n, 149.4, -92.0))[:, None]
    m2 = nf.measure(x2, fs, 50.0)
    check("the detected frequency 49.8 Hz (±0.1)", abs(m2["hum"]["f_mains"] - 49.8) < 0.1, "%.3f Hz" % m2["hum"]["f_mains"])
    k2 = {c["k"]: c for c in m2["hum"]["comps"]}
    check("the 50 Hz level even with a mains deviation (±0.6 dB)", 1 in k2 and abs(k2[1]["lev_db"][0] + 86.0) < 0.6, str(k2.get(1, {}).get("lev_db")))
    x3 = white(fs, n, -78.0, seed=3) + tone(fs, n, 60.0, -85.0)[:, None] + tone(fs, n, 180.0, -90.0)[:, None]
    m3 = nf.measure(x3, fs, 50.0)
    check("60 Hz hum with 50 Hz set: the 60 Hz line is among the tonal lines (the silence is not ignored)", any(abs(t[0] - 60.0) < 1.0 for t in m3["tones"]), str([(round(t[0], 1), round(t[1], 1)) for t in m3["tones"]]))
    m3b = nf.measure(x3, fs, 60.0)
    check("with 60 Hz set it is hum: 60 and 180 Hz", {1, 3} <= {c["k"] for c in m3b["hum"]["comps"]} and abs(m3b["hum"]["f_mains"] - 60.0) < 0.1)

    print("\n== Without hum: noise only")
    x4 = white(fs, n, -82.0, seed=4)
    m4 = nf.measure(x4, fs, 50.0)
    check("hum not detected, noise −82 dBFS (±0.4)", not m4["hum"]["detected"] and m4["hum"]["total_db"] is None and all(abs(v + 82.0) < 0.4 for v in m4["tot_db"]),
          "%s" % ["%.2f" % v for v in m4["tot_db"]])
    check("without hum the noise without hum = the total noise", all(abs(a - b) < 0.05 for a, b in zip(m4["tot_db"], m4["res_db"])))

    print("\n== Another tonal line outside the hum (a switching power supply 15.6 kHz)")
    x5 = white(fs, n, -80.0, seed=5) + tone(fs, n, 15625.0, -92.0)[:, None]
    m5 = nf.measure(x5, fs, 50.0)
    check("the 15.6 kHz line found, −92 dBFS (±1 dB)", m5["tones"] and abs(m5["tones"][0][0] - 15625.0) < 15 and abs(m5["tones"][0][1] + 92.0) < 1.0, str([(round(t[0]), round(t[1], 1)) for t in m5["tones"]]))

    print("\n== A quiet section: a click in the middle is left out")
    n10 = int(10 * fs)
    x6 = white(fs, n10, -80.0, seed=6)
    x6[int(4.0 * fs):int(4.2 * fs)] += np.random.default_rng(9).normal(0, 3e-3, (int(0.2 * fs), 2))
    q = nf.quiet_segment(x6, fs, int(0.3 * fs), int(9.7 * fs))
    check("the longer section after the click is selected (≥ 5 s, starts after 4.2 s)", "a" in q and q["run_s"] >= 5.0 and q["a"] >= int(4.2 * fs) - int(0.3 * fs), str({k: v for k, v in q.items() if k != "dropped"}))
    check("the click is among the omitted blocks", q.get("dropped") and any(a / fs < 4.2 and b / fs > 4.0 for a, b in q["dropped"]), str(q.get("dropped")))
    q2 = nf.quiet_segment(x6, fs, int(0.3 * fs), int(1.4 * fs))
    check("too short silence (1.1 s): a reason, not an exception", "reason" in q2 and "1." in q2["reason"], str(q2))
    x7 = white(fs, n10, -80.0, seed=7)
    q3 = nf.quiet_segment(x7, fs, 0, n10, max_s=4.0)
    check("at most max_s seconds, the last ones before the end of the section", q3["run_s"] <= 4.01 and abs(q3["b"] - n10) < int(0.3 * fs), "%.2f s, b=%d" % (q3["run_s"], q3["b"]))

    print("\n== Needle drop: silence before the impact with hum (integration)")
    tmp = tempfile.mkdtemp(prefix="vsa_nf_")
    st = Setup(arm_eff_mass_g=12, cart_mass_g=6, hardware_mass_g=1, compliance_cu=25, cart_type="MM", vtf_rec_g=1.8)
    dur, t_hit = 12.0, 5.0
    nd = int(dur * fs)
    xd = white(fs, nd, -82.0, seed=11) + synth.drop_signal(fs, 0, nd, t_hit, f0=9.0, zeta=0.11)
    xd[:, 0] += tone(fs, nd, 50.0, -88.0) + tone(fs, nd, 100.0, -91.0)
    xd[:, 1] += tone(fs, nd, 50.0, -86.0) + tone(fs, nd, 100.0, -93.0)
    pd_ = os.path.join(tmp, "drop_hum.wav")
    gen.write_wav24(pd_, xd.astype(np.float32), fs)
    rd = run_analysis(pd_, get_track("ortofon", 0), st, record_history=False)
    k = rd.key
    check("history keys: nd_hum_dbfs ≈ −85.2 (the worse channel R: −86 ⊕ −93)", "nd_hum_dbfs" in k and abs(k["nd_hum_dbfs"] + 85.2) < 0.7, str(k.get("nd_hum_dbfs")))
    check("the key nd_hum_hz ≈ 50.0", abs(k.get("nd_hum_hz", 0) - 50.0) < 0.1, str(k.get("nd_hum_hz")))
    check("the key nd_noise_dbfs ≈ −82 (noise without hum, ±0.6)", abs(k.get("nd_noise_dbfs", 0) + 82.0) < 0.6, str(k.get("nd_noise_dbfs")))
    check("the key nd_noise_a_dbfs (A-weighted) corresponds to the theory (±0.7)", abs(k.get("nd_noise_a_dbfs", 0) - a_expected(-82.0, fs)) < 0.7, "%s vs %.2f" % (k.get("nd_noise_a_dbfs"), a_expected(-82.0, fs)))
    check("the key nd_hum_excess_db (hum above the noise without hum) is a number", "nd_hum_excess_db" in k and np.isfinite(k["nd_hum_excess_db"]), str(k.get("nd_hum_excess_db")))
    txt = " ".join("%s %s" % (m_.name, m_.value) for m_ in rd.metrics)
    check("the metric rows: hum, noise without hum and silence before the impact", "Hum" in txt and "Noise without hum" in txt and "Silence before the impact" in txt, txt[:200])
    check("a finding about the hum appears (info/warn/ok with a number −8x dBFS)", any(("hum" in f.text.lower()) for f in rd.findings), "; ".join(f.text[:60] for f in rd.findings))
    ttl = [sp.title for sp in rd.plots]
    check("graphs: the spectrum of the silence and the 1/3-octave noise", any("Spectrum of the silence" in t for t in ttl) and any("1/3-octave" in t for t in ttl), str(ttl))
    from matplotlib.figure import Figure
    ok_draw = True
    for sp in rd.plots:
        if "silence" in sp.title or "1/3-octave" in sp.title:
            try:
                fg = Figure()
                sp.draw(fg.add_subplot(111))
            except Exception as e:                      # noqa: BLE001
                ok_draw = False
                print("      exception while drawing:", sp.title, e)
    check("the noise graphs are drawn without an exception", ok_draw)
    check("the badge of the noise graphs: raw signal", all(sp.signal == "raw" for sp in rd.plots if "silence" in sp.title or "1/3-octave" in sp.title))
    check("the ‘scope’ edit is in the list of edits and is not in the badge of the other graphs", any(e.kind == "scope" for e in rd.edits)
          and "silence" not in __import__("vsa.edits", fromlist=["x"]).badge_text(rd))
    d = session.result_to_dict(rd)
    back = session.result_from_dict(d, rd.track)
    check("session: the edits including ‘scope’ are saved and loaded", [(e.kind, e.label) for e in back.edits] == [(e.kind, e.label) for e in rd.edits])

    print("\n== Needle drop: too short silence before the impact")
    ns = int(5.0 * fs)
    xs = white(fs, ns, -82.0, seed=12) + synth.drop_signal(fs, 0, ns, 1.0, f0=9.0, zeta=0.11)
    ps = os.path.join(tmp, "drop_short.wav")
    gen.write_wav24(ps, xs.astype(np.float32), fs)
    rs = run_analysis(ps, get_track("ortofon", 0), st, record_history=False)
    check("short silence (1 s): the resonance is determined, the noise is skipped with a note, without noise keys",
          "nd_f0_hz" in rs.key and "nd_noise_dbfs" not in rs.key and any("noise" in n_[1].lower() and "silence" in n_[1].lower() for n_ in rs.notes), str([n_[1][:80] for n_ in rs.notes]))

    print("\n== Needle drop: pure silence without hum")
    xc = white(fs, nd, -82.0, seed=13) + synth.drop_signal(fs, 0, nd, t_hit, f0=9.0, zeta=0.11)
    pc = os.path.join(tmp, "drop_clean.wav")
    gen.write_wav24(pc, xc.astype(np.float32), fs)
    rc = run_analysis(pc, get_track("ortofon", 0), st, record_history=False)
    check("without hum: nd_hum_dbfs is not there, the noise is", "nd_hum_dbfs" not in rc.key and "nd_noise_dbfs" in rc.key, str({kk: vv for kk, vv in rc.key.items() if kk.startswith("nd_n") or kk.startswith("nd_h")}))
    check("without hum: the finding ‘not detected’", any("not detected" in f.text.lower() or "not detected" in f.text for f in rc.findings), "; ".join(f.text[:70] for f in rc.findings))

    print("\n" + ("DONE: ALL OK" if not FAILS else "FAILURES (%d): %s" % (len(FAILS), "; ".join(FAILS))))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
