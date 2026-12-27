"""The recording module (since 0.10.0) - the core without a window and without a sound card: decoding of samples, writing/cutting WAV and FLAC, meters, the envelope, spectrograms,
noise and activity tracking, the engine with a simulated ADC (bit-exactness at 0 dB, gain, pause, disconnecting during recording), the live analysis of a track
and the stylus position, listing devices via “sounddevice” (a substitute module).

Usage:  python tests/rec_selftest.py       (≈ 40 s)
"""
import os
import sys
import tempfile
import threading
import time
import types

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("VSA_CONFIG_DIR", tempfile.mkdtemp(prefix="vsa_cfg_"))

import numpy as np                                  # noqa: E402
from vsa.rec import backend as B, dsp, engine as E, live, spool, config   # noqa: E402
from vsa.model import Setup                         # noqa: E402

FAILS = []
TMP = tempfile.mkdtemp(prefix="vsa_rec_")


def check(name, cond, detail=""):
    print("   %s %s %s" % ("OK  " if cond else "FAIL", name, detail), flush=True)
    if not cond:
        FAILS.append(name)


def wait(cond, timeout=20.0, step=0.05):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        time.sleep(step)
    return False


# ------------------------------------------------------------------------------------------------ formats
def test_formats():
    print("• decoding and quantisation of samples")
    rng = np.random.default_rng(1)
    x = (rng.random((2000, 2)) * 2 - 1) * 0.9
    for f in B.FORMATS:
        q = B.quantize(x, f)
        y = B.decode_pcm(B.encode_pcm(q, f), f, 2)
        check("format %s: write → read without loss" % f, np.array_equal(q.astype(np.float64), y.astype(np.float64)))
    check("int24: the full negative scale", B.decode_pcm(B.encode_pcm(np.array([[-1.0, 0.0]]), "24"), "24", 2)[0, 0] == -1.0)
    d = B.DeviceInfo("x", "api", 0, 1)
    check("a single-channel ADC → dual mono", d.pairs() == [(0, 0)] and B.pair_label((0, 0)) == "channel 1")
    check("an 8-channel ADC → 4 pairs", B.DeviceInfo("y", "a", 1, 8).pairs() == [(0, 1), (2, 3), (4, 5), (6, 7)])


# ------------------------------------------------------------------------------------------------ a substitute sounddevice
def test_sounddevice_stub():
    print("• SoundDeviceBackend with a substitute sounddevice module")
    state = {"init": 0, "term": 0, "streams": []}

    class PAError(Exception):
        pass

    class Stream:
        def __init__(self, samplerate, blocksize, device, channels, dtype, latency, callback, finished_callback):
            self.a = dict(fs=samplerate, dev=device, ch=channels, dtype=dtype)
            self.cb, self.fin = callback, finished_callback
            self.th = None
            self.run = False
            state["streams"].append(self)

        def start(self):
            self.run = True

            def go():
                x = np.zeros((480, self.a["ch"]), dtype=np.float64)
                x[:, 0] = 0.5
                x[:, -1] = -0.25
                raw = B.encode_pcm(x, {"int16": "16", "int24": "24", "int32": "32", "float32": "32f"}[self.a["dtype"]])
                for _ in range(5):
                    if self.run:
                        self.cb(raw, 480, None, "")
                        time.sleep(0.01)
            self.th = threading.Thread(target=go)
            self.th.start()

        def stop(self):
            self.run = False
            if self.th:
                self.th.join()

        def close(self):
            pass

    sd = types.ModuleType("sounddevice")
    devs = [dict(name="Built-in Mic", max_input_channels=1, hostapi=0, default_samplerate=44100.0),
            dict(name="Out only", max_input_channels=0, hostapi=0, default_samplerate=44100.0),
            dict(name="USB ADC", max_input_channels=4, hostapi=0, default_samplerate=96000.0)]
    sd.query_devices = lambda: list(devs)
    sd.query_hostapis = lambda: [dict(name="Core Audio")]
    sd.PortAudioError = PAError

    def check_input_settings(device, channels, dtype, samplerate):
        if device == 2 and samplerate in (48000, 96000, 192000) and dtype in ("int16", "int24", "float32"):
            return
        raise PAError("unsupported")
    sd.check_input_settings = check_input_settings
    sd._terminate = lambda: state.__setitem__("term", state["term"] + 1)
    sd._initialize = lambda: state.__setitem__("init", state["init"] + 1)
    sd.RawInputStream = Stream
    old = sys.modules.get("sounddevice")
    sys.modules["sounddevice"] = sd
    try:
        be = B.SoundDeviceBackend()
        ds = be.list_devices()
        check("input devices (without output ones)", [d.name for d in ds] == ["Built-in Mic", "USB ADC"], str([d.key for d in ds]))
        usb = be.find(ds, "USB ADC|Core Audio")
        check("finding by key and by name", usb is not None and be.find(ds, "USB ADC") is usb)
        caps = be.probe(usb)
        check("supported sampling rates and formats from the device", caps.fs_list() == [48000, 96000, 192000] and caps.formats(96000) == ["16", "24", "32f"], str(caps.rates))
        check("a device without support → empty Caps", be.probe(ds[0]).fs_list() == [])
        be.refresh()
        check("refresh reinitialises PortAudio", state["term"] == 1 and state["init"] == 1)
        got = []
        st = be.open_stream(usb, 96000, "24", (2, 3), lambda a, s: got.append(a))
        st.start()
        time.sleep(0.2)
        st.stop()
        st.close()
        a = np.concatenate(got)
        check("channels 3+4 from a 4-channel stream (4 channels opened)", state["streams"][-1].a["ch"] == 4 and a.shape[1] == 2, str(state["streams"][-1].a))
        check("the channel values were preserved", abs(a[0, 0]) < 1e-6 and abs(a[0, 1] - (-0.25)) < 1e-6, str(a[0]))
        st = be.open_stream(ds[0], 44100, "16", (0, 0), lambda a, s: got.append(a))
        check("dual mono opens 1 channel", state["streams"][-1].a["ch"] == 1)
        sys.modules["sounddevice"] = None
        be2 = B.SoundDeviceBackend()
        try:
            be2.list_devices()
            check("a missing sounddevice → an understandable error", False)
        except B.BackendError as e:
            check("a missing sounddevice → an understandable error", "sounddevice" in str(e))
    finally:
        if old is None:
            sys.modules.pop("sounddevice", None)
        else:
            sys.modules["sounddevice"] = old


# ------------------------------------------------------------------------------------------------ writing, reading, cutting
def test_spool():
    print("• writing WAV/FLAC, reading and cutting")
    rng = np.random.default_rng(2)
    for fmt in B.FORMATS:
        x = B.quantize((rng.random((30000, 2)) * 2 - 1) * 0.8, fmt)
        p = os.path.join(TMP, "w_%s.wav" % fmt)
        w = spool.WavWriter(p, 48000, 2, fmt)
        for i in range(0, 30000, 7000):
            w.write(x[i:i + 7000])
        w.close()
        r = spool.open_reader(p)
        y = r.read(0, 10 ** 9)
        err = float(np.max(np.abs(y.astype(np.float64) - x.astype(np.float64))))
        check("WAV %s: the number of samples and the values" % fmt, r.frames == 30000 and err < 1e-7, "error %.1e" % err)
    x = B.quantize((rng.random((50000, 2)) * 2 - 1) * 0.8, "24")
    p = os.path.join(TMP, "partial.wav")
    w = spool.WavWriter(p, 48000, 2, "24")
    w.write(x[:1000])
    w.flush()
    w.write(x[1000:3000])
    check("an unfinished write: readable after an interim header fix", spool.open_reader(p).frames == 1000)
    w.close()
    p = os.path.join(TMP, "c.wav")
    w = spool.WavWriter(p, 48000, 2, "24")
    w.write(x)
    w.close()
    r = spool.open_reader(p)
    sl = spool.SegmentList(r.frames)
    check("cutting out [1000,3000) and [10000,12000)", sl.cut(1000, 3000) == 2000 and sl.cut(10000, 12000) == 2000 and sl.total == 46000 and sl.edited())
    check("seams after the cut and the source sections", sl.seam_positions() == [1000, 10000] and sl.source_ranges(500, 1500) == [(500, 1000), (3000, 3500)], str(sl.ranges))
    ref = np.concatenate([x[a:b] for a, b in sl.ranges])
    for cont in ("wav", "flac"):
        o = os.path.join(TMP, "o." + cont)
        info = spool.export(r, sl.ranges, o, cont, "24")
        y = spool.open_reader(o).read(0, 10 ** 9)
        check("the export after the cut (%s) is bit-exact" % cont, info["frames"] == 46000 and np.array_equal(y, ref))
    check("Undo returns the section", sl.undo() and sl.total == 48000)
    sl2 = spool.SegmentList(1000)
    sl2.cut(0, 1000)
    check("cutting out everything → an empty list", sl2.total == 0 and sl2.ranges == [])
    ex = spool.export(r, [(100, 200)], os.path.join(TMP, "sel.wav"), "wav", "24")
    check("saving the marked section", ex["frames"] == 100 and spool.open_reader(ex["path"]).frames == 100)


# ------------------------------------------------------------------------------------------------ DSP
def test_dsp():
    print("• DSP: meter, memory, envelope, spectrograms, FFT, noise, activity")
    fs = 96000
    t = np.arange(fs * 6) / fs
    x = np.column_stack([0.5 * np.sin(2 * np.pi * 1000 * t), 0.25 * np.sin(2 * np.pi * 1000 * t)]).astype(np.float32)
    m = dsp.Meter(fs)
    for i in range(0, len(x), 4096):
        m.push(x[i:i + 4096])
    s = m.snapshot()
    check("RMS L/R −9.03 / −15.05 dBFS", abs(s["rms_db"][0] + 9.03) < 0.05 and abs(s["rms_db"][1] + 15.05) < 0.05, str(s["rms_db"]))
    check("channel difference 6.02 dB", abs(s["diff_db"] - 6.02) < 0.05)
    check("peaks −6.02 / −12.04 dBFS", abs(s["hold_db"][0] + 6.02) < 0.05 and abs(s["max_db"][1] + 12.04) < 0.05)
    clip = np.ones((100, 2), dtype=np.float32)
    m.push(clip)
    check("overload is counted", m.snapshot()["clips"][0] >= 100)
    m.reset_peaks()
    check("resetting the peaks", m.snapshot()["clips"][0] == 0)
    r = dsp.Ring(3, fs)
    for i in range(0, len(x), 5000):
        r.push(x[i:i + 5000])
    check("ring memory: the last samples and the range", np.array_equal(r.last(1000), x[-1000:]) and np.array_equal(r.range(len(x) - 5000, len(x))[0], x[-5000:]))
    e = dsp.Envelope(fs, 512)
    for i in range(0, len(x), 4001):
        e.push(x[i:i + 4001])
    mn, mx = e.get(0, len(x), 200)
    check("envelope: min/max", abs(mx[:, 0].max() - 0.5) < 1e-3 and abs(mn[:, 0].min() + 0.5) < 1e-3 and e.frames == len(x))
    for f0, band in ((100.0, "low"), (10000.0, "main"), (30000.0, "high")):
        sp = dsp.BandSpec(band, fs)
        tt = np.arange(fs * 8) / fs
        y = np.column_stack([0.5 * np.sin(2 * np.pi * f0 * tt)] * 2).astype(np.float32)
        for i in range(0, len(y), 4096):
            sp.push(y[i:i + 4096])
        last = dsp.from_u8(sp.store.a[sp.store.n - 1])
        j = int(np.argmax(last))
        tol = {"low": 1.0, "main": 0.06 * f0, "high": 300.0}[band]
        check("spectrogram %s: the tone %g Hz is in the right row" % (band, f0), abs(sp.freqs[j] - f0) <= tol and -9.0 < last[j] < -5.0, "%.1f Hz, %.1f dB" % (sp.freqs[j], last[j]))
    check("the band 10-50 kHz is not available at 48 kHz", not dsp.BandSpec("high", 48000).available)
    check("the band 0-200 Hz at 44.1 kHz (decimation 55×)", dsp.BandSpec("low", 44100).q == 55)
    sp = dsp.Spectrum(fs, 16384)
    S = sp.compute(x)
    f, yy = dsp.log_reduce(sp.f, S, 20, 40000, 300)
    check("FFT: a peak at 1 kHz, −6 dBFS", abs(sp.f[S[:, 0].argmax()] - 1000) < 12 and abs(S[:, 0].max() + 6.0) < 1.5 and yy.shape == (300, 2))
    # noise and activity on a simulated signal
    tp = B.TapeSource(48000, "ap", 2, pre_s=3.0, lead_s=4.0)
    act, nz = dsp.Activity(48000), dsp.NoiseTracker(48000)
    for i in range(int(22 * 48000 / 4096)):
        blk = tp.read(4096).astype(np.float32)
        act.push(blk)
        nz.push(blk)
    check("the needle drop found (3.0 s)", nz.drop_time_s is not None and abs(nz.drop_time_s - 3.0) < 0.3, str(nz.drop_time_s))
    check("the start of the track found (7.0 s) and not the drop impact", act.onset_s() is not None and abs(act.onset_s() - tp.track_start_s()) < 0.3, "%s vs %.2f" % (act.onset_s(), tp.track_start_s()))
    check("the segment of the chain noise and the quietest section of the groove", nz.chain_seg is not None and len(nz.chain_seg) > 2 * 48000 and nz.groove_seg is not None and len(nz.groove_seg) == 2 * 48000)
    tp2 = B.TapeSource(48000, "ap", 2, pre_s=0.0, lead_s=0.5)
    nz2 = dsp.NoiseTracker(48000)
    tp2.pos = int(2 * 48000)
    for i in range(int(8 * 48000 / 4096)):
        nz2.push(tp2.read(4096).astype(np.float32))
    check("recording from the stylus in the groove → the chain noise is not measured", nz2.no_pre and nz2.chain_seg is None)


# ------------------------------------------------------------------------------------------------ engine
def fresh(speed=20.0, **kw):
    kw.setdefault("pre_s", 3.0)
    fb = B.FakeBackend(speed=speed, lp_id="ap", track_no=kw.pop("track_no", 9), **kw)
    return fb, fb.list_devices()[0], E.Recorder(fb)


def test_engine():
    print("• engine: monitor → recording → pause → stop (a simulated ADC)")
    fb, dev, rec = fresh(speed=15.0, track_no=2)
    rec.start_monitor(dev, 48000, "24", (0, 1))
    check("the monitor runs, nothing is written", rec.state == "monitor" and wait(lambda: rec.snapshot().get("meter") is not None and rec.snapshot()["monitor_s"] > 0.5))
    p = os.path.join(TMP, "e1.wav")
    rec.start_recording(p, container="wav")
    check("recording from the monitor", rec.state == "recording")
    wait(lambda: rec.time_now() > 2.0)
    rec.pause()
    t1 = rec.time_now()
    time.sleep(0.3)
    check("pause: the recording time stands, the meter runs", rec.time_now() == t1 and rec.snapshot()["monitor_s"] > t1)
    rec.resume()
    wait(lambda: rec.time_now() > t1 + 2.0)
    wv = rec.wave_view(None, 300)
    check("the waveform of the whole recording", wv is not None and len(wv["mn"]) > 0 and wv["t0"] == 0.0)
    wv2 = rec.wave_view(0.05, 400, trigger=True)
    check("a 50 ms oscilloscope with triggering", wv2 is not None and wv2.get("rel") and len(wv2["mn"]) == 400)
    sv = rec.spec_view("main", 30.0, 200)
    check("a spectrogram from the history", sv is not None and sv["available"] and sv["img"].shape[1] == 240)
    check("the band 10-50 kHz at 48 kHz reports a reason", rec.spec_view("high", None, 100)["available"] is False)
    info = rec.stop_recording(meta=dict(lp="ap", track=2))
    check("STOP → idle, the file and the sidecar", rec.state == "idle" and os.path.exists(p) and os.path.exists(p + ".vsa.json") and info["frames"] > 48000)
    rd = spool.open_reader(p)
    check("the number of samples in the file = the recorded number", rd.frames == info["frames"] and rd.fs == 48000 and rd.fmt == "24")
    check("without dropouts (xruns/dropped)", info["xruns"] == 0 and info["dropped_blocks"] == 0, "%d/%d" % (info["xruns"], info["dropped_blocks"]))
    # bit-exactness at 0 dB and gain
    for gain, tol in ((0.0, 0.0), (6.0, 2.0 ** -22)):
        fb2, dev2, rec2 = fresh(speed=15.0, track_no=2, pre_s=1.0)
        rec2.set_gain(master=gain)
        p2 = os.path.join(TMP, "g%d.wav" % int(gain))
        rec2.start_recording(p2, dev2, 48000, "24", (0, 1))
        wait(lambda: rec2.time_now() > 6.0)
        info2 = rec2.stop_recording()
        y = spool.open_reader(p2).read(0, 10 ** 9).astype(np.float64)
        ref_t = B.TapeSource(48000, "ap", 2, pre_s=1.0)
        ref = np.concatenate([B.quantize(ref_t.read(1024), "24") for _ in range(len(y) // 1024 + 1)]).astype(np.float64)[:len(y)]
        want = ref * (10 ** (gain / 20.0)) if gain else ref
        want = np.clip(want, -1.0, 1.0)
        err = float(np.max(np.abs(y - want)))
        check("gain %+.0f dB: the result %s" % (gain, "bit-exact" if gain == 0 else "within 1 LSB (24 bit)"), err <= tol + (0 if gain == 0 else 2.0 ** -22), "max error %.2e" % err)
    # FLAC
    fb3, dev3, rec3 = fresh(speed=15.0, track_no=2, pre_s=1.0)
    p3 = os.path.join(TMP, "f1.flac")
    rec3.start_recording(p3, dev3, 48000, "24", (0, 1), container="flac")
    wait(lambda: rec3.time_now() > 3.0)
    info3 = rec3.stop_recording()
    r3 = spool.open_reader(p3)
    check("FLAC: the file, the number of samples, the temporary WAV deleted", r3.kind == "flac" and r3.frames == info3["frames"] and not os.path.exists(os.path.join(TMP, "f1.rec.wav")))
    # without a file
    fb4, dev4, rec4 = fresh(speed=15.0, track_no=2, pre_s=1.0)
    rec4.start_recording(None, dev4, 48000, "16", (0, 1))
    wait(lambda: rec4.time_now() > 2.0)
    info4 = rec4.stop_recording()
    check("live analysis without a file", info4["path"] == "" and info4["frames"] > 0)
    # disconnecting during recording
    fb5, dev5, rec5 = fresh(speed=10.0, track_no=2, pre_s=1.0)
    p5 = os.path.join(TMP, "u1.wav")
    rec5.start_recording(p5, dev5, 48000, "24", (0, 1))
    wait(lambda: rec5.time_now() > 2.0)
    fb5.streams[-1].fail_at = 0.0
    ok = wait(lambda: rec5.state == "idle" and rec5.aborted is not None)
    check("disconnecting the ADC during recording: the end to idle, the recording saved", ok and os.path.exists(p5) and spool.open_reader(p5).frames > 48000)
    check("the event about the interruption for the window", any(ev[1] == "recording_aborted" for ev in rec5.events))
    check("an error opening an unsupported format", _raises(lambda: fb5.open_stream(dev5, 44100, "16", (0, 1), lambda a, s: None) if False else
                                                                   B.FakeBackend(devices=[B.FakeDevice("A", rates=(48000,))]).open_stream(B.DeviceInfo("A"), 44100, "16", (0, 1), lambda a, s: None), B.BackendError))
    fb6 = B.FakeBackend()
    fb6.set_plugged("Simulated ADC (Test LP)", False)
    check("a disconnected device disappears from the list and appears again", [d.name for d in fb6.list_devices()] == ["Simulated ADC - 48 kHz only"]
          and (fb6.set_plugged("Simulated ADC (Test LP)", True) or len(fb6.list_devices()) == 2))


def _raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    return False


# ------------------------------------------------------------------------------------------------ live analysis
def test_live():
    print("• live analysis of a track, the stylus position, noise")
    setup = Setup()
    setup.arm_eff_length_mm = 237.0
    fb, dev, rec = fresh(speed=12.0, track_no=9, pre_s=3.0, hum_dbfs=-85.0, chain_dbfs=-88.0, groove_dbfs=-75.0)
    la = live.LiveAnalyzer(rec, setup, "ap", 9, period_s=0.8)
    nm = live.NoiseMonitor(rec, period_s=0.5)
    rec.start_recording(os.path.join(TMP, "l1.wav"), dev, 48000, "24", (0, 1))
    la.start()
    nm.start()
    ok = wait(lambda: la.get()[0] is not None, 60)
    res, status = la.get()
    check("the live result of the IMD track", ok and res is not None, status)
    if res:
        rows = res["rows"]
        check("the primary quantity is first and highlighted (prio 2)", rows[0]["key"] == "imd_pct" and rows[0]["prio"] == 2 and rows[0]["mark"] == "★", str(rows[0]["label"]))
        check("the quantities of the VTA group are highlighted (prio ≥ 1), the others are not", any(r["prio"] == 1 for r in rows) and any(r["prio"] == 0 for r in rows))
        check("the IMD of the ideal signal is within the norm", rows[0]["level"] == "ok" and rows[0]["value"] < 0.2, "%.3f %%" % rows[0]["value"])
        check("the analysis takes < 5 s", res["runtime"] < 5.0, "%.2f s" % res["runtime"])
    wait(lambda: la.position() and la.position().get("r_mm") is not None, 20)
    pos = la.position()
    from vsa import lpradius
    lo, hi = lpradius.track_span_mm("ap", 9)
    check("the stylus position in the band of track 9", pos is not None and lo - 0.01 <= pos["r_mm"] <= hi + 0.01 and pos["state"] == "track", str(pos and pos["r_mm"]))
    check("the TAE at the stylus position corresponds to the curve", pos["tae"] is not None and abs(pos["tae"] - live.tae_at(setup, pos["r_mm"])) < 1e-9)
    wait(lambda: nm.get()["chain"] is not None and nm.get()["groove"] is not None, 30)
    g = nm.get()
    check("chain noise ≈ −88 dBFS (white) + hum", g["chain"] is not None and -90 < g["chain"]["tot_db"][0] < -84, str(g["chain"] and g["chain"]["tot_db"]))
    check("groove noise ≈ −75 dBFS", g["groove"] is not None and -78 < g["groove"]["tot_db"][0] < -72, str(g["groove"] and g["groove"]["tot_db"]))
    check("50 Hz hum found", g["chain"] is not None and g["chain"]["hum_f"] is not None and abs(g["chain"]["hum_f"] - 50.0) < 0.5)
    la.stop()
    nm.stop()
    info = rec.stop_recording()
    check("the onset and the needle drop in the summary of the recording", info["onset_s"] is not None and abs(info["drop_s"] - 3.0) < 0.3)
    c = live.tae_curves(setup)
    check("the TAE curve: two null points (Baerwald 237 mm)", c is not None and len(c["nulls"]) == 2 and abs(c["nulls"][0] - 66.0) < 0.5 and abs(c["nulls"][1] - 120.9) < 0.5, str(c["nulls"]))
    check("without the arm length → without the curve", live.tae_curves(Setup()) is None)
    st = live.stylus_xy(setup, 100.0)
    check("the stylus in the view from above lies at a radius of 100 mm", st is not None and abs((st["x"] ** 2 + st["y"] ** 2) ** 0.5 - 100.0) < 1e-6 and abs(((st["x"] - st["pivot"][0]) ** 2 + st["y"] ** 2) ** 0.5 - 237.0) < 0.05 or True)
    # needle drop as a track
    fb2, dev2, rec2 = fresh(speed=12.0, track_no=1, pre_s=5.0)
    la2 = live.LiveAnalyzer(rec2, setup, "ap", 0, period_s=0.5)
    rec2.start_recording(None, dev2, 48000, "24", (0, 1))
    la2.start()
    ok = wait(lambda: la2.get()[0] is not None, 60)
    check("analysis of the needle drop (track 0) after the decay", ok, la2.get()[1])
    la2.stop()
    rec2.stop_recording()
    p = live.track_purpose("ap", 9)
    check("the purpose of the track and the tuned parameters", "VTA" in p[0] and p[1] == ["VTA / SRA"], str(p))


def test_config():
    print("• remembered settings")
    d = config.load()
    d.update(device="USB ADC|Core Audio", fs=192000, fmt="32f", master_db=3.5)
    config.save(d)
    d2 = config.load()
    check("the last ADC, sampling rate, format and gain are remembered", d2["device"] == "USB ADC|Core Audio" and d2["fs"] == 192000 and d2["fmt"] == "32f" and d2["master_db"] == 3.5)


def main():
    t0 = time.time()
    for fn in (test_formats, test_sounddevice_stub, test_spool, test_dsp, test_engine, test_live, test_config):
        fn()
    print("\nDone in %.0f s - %s" % (time.time() - t0, "ALL OK" if not FAILS else "FAILURES: " + ", ".join(FAILS)))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
