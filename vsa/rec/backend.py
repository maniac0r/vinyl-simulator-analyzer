"""Audio interface of the recording module: the list of ADCs, supported parameters and the input stream.

Two types:
  SoundDeviceBackend - real devices via the `sounddevice` library (PortAudio); on macOS/Windows PortAudio is part of the package,
                       on Linux the system library is needed (Debian/Ubuntu: `sudo apt install libportaudio2`).
  FakeBackend        - a simulated ADC that “plays” the ideal Test LP (or one of its tracks) with realistic noise, hum and needle drop;
                       for tests and demonstration without hardware (turned on in the window or by the environment variable VSA_FAKE_ADC=1).

Sample formats (`fmt`): "16", "24", "32" (integer) and "32f" (float). The stream hands over blocks of float (n, 2) in the range ±1 (int32 as float64,
so that precision is not lost) and a status flag (an empty string = no error).
"""
from ..i18n import tl
import math
import threading
import time
from dataclasses import dataclass, field

import numpy as np

CANDIDATE_RATES = (44100, 48000, 88200, 96000, 176400, 192000, 352800, 384000)
FORMATS = ("16", "24", "32", "32f")
FORMAT_LABEL = {"16": "16 bit", "24": "24 bit", "32": tl("32 bit (integer)"), "32f": "32 bit (float)"}
FORMAT_DTYPE = {"16": "int16", "24": "int24", "32": "int32", "32f": "float32"}
FORMAT_BITS = {"16": 16, "24": 24, "32": 32, "32f": 32}
HOSTAPI_ORDER = (tl("ASIO"), "Core Audio", tl("WASAPI"), tl("ALSA"), "JACK Audio Connection Kit", "Windows WDM-KS", "Windows DirectSound", tl("MME"))


class BackendError(Exception):
    """An error of the audio interface with a message understandable for the user."""


@dataclass
class DeviceInfo:
    name: str
    hostapi: str = ""
    index: int = -1
    max_in: int = 2
    default_fs: float = 48000.0

    @property
    def key(self):
        return "%s|%s" % (self.name, self.hostapi)

    def label(self, with_api=True):
        return "%s [%s]" % (self.name, self.hostapi) if (with_api and self.hostapi) else self.name

    def pairs(self):
        """Possible pairs of channels (numbered from 0): (0,1), (2,3)…; a single-channel device → (0,0) = double mono."""
        if self.max_in < 2:
            return [(0, 0)]
        return [(i, i + 1) for i in range(0, self.max_in - 1, 2)]


@dataclass
class Caps:
    """Supported parameters of the device: {sampling rate: [formats]}."""
    rates: dict = field(default_factory=dict)

    def fs_list(self):
        return sorted(self.rates)

    def formats(self, fs):
        return [f for f in FORMATS if f in self.rates.get(int(fs), [])]

    def ok(self, fs, fmt):
        return fmt in self.rates.get(int(fs), [])


def pair_label(pair):
    a, b = pair
    return tl("channel %d") % (a + 1) if a == b else tl("channels %d + %d") % (a + 1, b + 1)


# ------------------------------------------------------------------------------------------ decoding
def decode_pcm(raw, fmt, nch):
    """Raw bytes from PortAudio → an array (n, nch): int16 → float32, int24 (3 bytes) → float32, int32 → float64, float32 → float32 (always a copy)."""
    if fmt == "16":
        a = np.frombuffer(raw, dtype="<i2").reshape(-1, nch)
        return a.astype(np.float32) * np.float32(1.0 / 32768.0)
    if fmt == "24":
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, nch, 3).astype(np.int32)
        v = b[..., 0] | (b[..., 1] << 8) | (b[..., 2] << 16)
        v = np.where(v >= 0x800000, v - 0x1000000, v)
        return v.astype(np.float32) * np.float32(1.0 / 8388608.0)
    if fmt == "32":
        a = np.frombuffer(raw, dtype="<i4").reshape(-1, nch)
        return a.astype(np.float64) * (1.0 / 2147483648.0)
    if fmt == "32f":
        return np.frombuffer(raw, dtype="<f4").reshape(-1, nch).copy()
    raise ValueError(tl("unknown format %r") % (fmt,))


def encode_pcm(x, fmt):
    """The opposite of decode_pcm (for tests and the simulated ADC): float → bytes. The values are rounded to the grid of the format and clipped."""
    x = np.asarray(x)
    nch = x.shape[1]
    if fmt == "16":
        return np.clip(np.round(x * 32768.0), -32768, 32767).astype("<i2").tobytes()
    if fmt == "24":
        v = np.clip(np.round(x.astype(np.float64) * 8388608.0), -8388608, 8388607).astype(np.int32)
        b = np.empty((x.shape[0], nch, 3), dtype=np.uint8)
        b[..., 0] = v & 0xFF
        b[..., 1] = (v >> 8) & 0xFF
        b[..., 2] = (v >> 16) & 0xFF
        return b.tobytes()
    if fmt == "32":
        return np.clip(np.round(x.astype(np.float64) * 2147483648.0), -2147483648, 2147483647).astype("<i4").tobytes()
    return x.astype("<f4").tobytes()


def quantize(x, fmt):
    """Rounds a float signal to the grid of the format (the simulated ADC)."""
    if fmt == "32f":
        return x.astype(np.float32)
    lsb = 1.0 / float(2 ** (FORMAT_BITS[fmt] - 1))
    top = 1.0 - lsb
    return np.clip(np.round(x / lsb) * lsb, -1.0, top).astype(np.float64 if fmt == "32" else np.float32)


# ------------------------------------------------------------------------------------------ base class
class Backend:
    kind = "base"

    def list_devices(self):
        raise NotImplementedError

    def refresh(self):
        """Finds out the list of devices again (PortAudio remembers it from startup). It must not be called while a stream is running."""
        return self.list_devices()

    def probe(self, dev):
        """Supported parameters of the device → Caps."""
        raise NotImplementedError

    def open_stream(self, dev, fs, fmt, pair, callback, error_cb=None, blocksize=0):
        """Opens a (not yet started) stream. callback(block(n,2), status:str). Returns an object with start(), stop(), close()."""
        raise NotImplementedError

    def find(self, devices, key_or_name, hostapi=None):
        """Finds a device in the list by the key “name|hostapi” (or just the name)."""
        if not key_or_name:
            return None
        name = key_or_name
        if "|" in key_or_name and hostapi is None:
            name, hostapi = key_or_name.rsplit("|", 1)
        for d in devices:
            if d.name == name and (hostapi is None or d.hostapi == hostapi):
                return d
        for d in devices:
            if d.name == name:
                return d
        return None


# ------------------------------------------------------------------------------------------ sounddevice
class SoundDeviceBackend(Backend):
    kind = "sounddevice"

    def __init__(self):
        self._lock = threading.Lock()
        self._sd = None

    def sd(self):
        if self._sd is None:
            try:
                import sounddevice as sd
            except ImportError:
                raise BackendError(tl("The library “sounddevice” is missing (pip install sounddevice). Without it the module can be tried out with the simulated ADC."))
            except OSError as e:
                raise BackendError(tl("The sounddevice library did not load: PortAudio was not found (%s).\nLinux (Debian/Ubuntu): sudo apt install libportaudio2") % e)
            self._sd = sd
        return self._sd

    def list_devices(self):
        sd = self.sd()
        with self._lock:
            try:
                devs = sd.query_devices()
                apis = sd.query_hostapis()
            except Exception as e:
                raise BackendError(tl("The list of audio devices cannot be obtained: %s") % e)
        out = []
        for i, d in enumerate(devs):
            try:
                if int(d["max_input_channels"]) < 1:
                    continue
                api = apis[int(d["hostapi"])]["name"]
                out.append(DeviceInfo(str(d["name"]), api, i, int(d["max_input_channels"]), float(d.get("default_samplerate") or 48000.0)))
            except Exception:
                continue

        def order(d):
            try:
                return (HOSTAPI_ORDER.index(d.hostapi), d.name.lower())
            except ValueError:
                return (len(HOSTAPI_ORDER), d.name.lower())
        out.sort(key=order)
        return out

    def refresh(self):
        """With closed streams it initialises PortAudio again so that it sees newly connected / disconnected devices."""
        sd = self.sd()
        with self._lock:
            try:
                sd._terminate()
                sd._initialize()
            except Exception:
                pass
        return self.list_devices()

    def probe(self, dev, nch=None):
        sd = self.sd()
        nch = nch or min(2, max(1, dev.max_in))
        caps = Caps()
        with self._lock:
            for fs in CANDIDATE_RATES:
                ok = []
                for fmt in FORMATS:
                    try:
                        sd.check_input_settings(device=dev.index, channels=nch, dtype=FORMAT_DTYPE[fmt], samplerate=fs)
                        ok.append(fmt)
                    except Exception:
                        pass
                if ok:
                    caps.rates[fs] = ok
        return caps

    def open_stream(self, dev, fs, fmt, pair, callback, error_cb=None, blocksize=0):
        sd = self.sd()
        nch = max(pair) + 1
        sel = list(pair)
        stopping = {"v": False}

        def cb(indata, frames, tinfo, status):
            try:
                a = decode_pcm(indata, fmt, nch)[:, sel]
                callback(a, str(status) if status else "")
            except Exception:
                pass

        def fin():
            if not stopping["v"] and error_cb is not None:
                error_cb(tl("The stream from the device ended unexpectedly (ADC disconnected?)."))
        try:
            with self._lock:
                    st = sd.RawInputStream(samplerate=fs, blocksize=int(blocksize) or 0, device=dev.index, channels=nch, dtype=FORMAT_DTYPE[fmt],
                                       latency="high", callback=cb, finished_callback=fin)
        except Exception as e:
            raise BackendError(tl("The device cannot be opened (%s, %d Hz, %s): %s") % (dev.name, fs, FORMAT_LABEL[fmt], e))
        return _SDStream(st, stopping)


class _SDStream:
    def __init__(self, st, stopping):
        self.st, self.stopping = st, stopping

    def start(self):
        try:
            self.st.start()
        except Exception as e:
            raise BackendError(tl("Recording cannot be started: %s") % e)

    def stop(self):
        self.stopping["v"] = True
        try:
            self.st.stop()
        except Exception:
            pass

    def close(self):
        self.stopping["v"] = True
        try:
            self.st.close()
        except Exception:
            pass


# ------------------------------------------------------------------------------------------ simulated ADC
class TapeSource:
    """A simulated signal from a turntable: the noise of the chain (+ hum), the needle drop, the groove noise and the ideal track (or a whole side) from `synth`.

    Time axis: [0, pre_s) the stylus hangs (only the noise of the chain and hum) → drop → `lead_s` s of the groove without signal → track(s) → decay.
    The levels can be changed (chain_dbfs, groove_dbfs, hum_dbfs) and the signal can be amplified (`level_db`, a simulation of the ADC gain)."""

    def __init__(self, fs, lp_id="ap", track_no=1, pre_s=4.0, lead_s=4.0, tail_s=8.0, seed=3, chain_dbfs=-92.0, groove_dbfs=-80.0,
                 hum_dbfs=-100.0, mains=50.0, level_db=0.0, side=None):
        from .. import synth
        self.synth = synth
        self.fs = int(fs)
        self.lp_id, self.track_no = lp_id, track_no
        self.pre_s, self.lead_s, self.tail_s = float(pre_s), float(lead_s), float(tail_s)
        self.rng = np.random.default_rng(seed)
        self.chain = 10 ** (chain_dbfs / 20.0)
        self.groove = 10 ** (groove_dbfs / 20.0)
        self.hum = 10 ** (hum_dbfs / 20.0)
        self.mains = mains
        self.gain = 10 ** (level_db / 20.0)
        self.pos = 0
        ref = synth._amp_ref(synth.REF_DBFS)
        plan = synth.build_plan(lp_id)
        segs = []
        if track_no is None:
            segs = [s for s in plan if s.kind == "track" and (side is None or s.side == side)]
        else:
            segs = [s for s in plan if s.kind == "track" and s.no == track_no][:1]
        if not segs:
            raise BackendError(tl("Simulated ADC: track %s is not in the LP %s") % (track_no, lp_id))
        self.items = []          # (i0, i1, render, n, fade)
        t = self.pre_s + 0.02 + self.lead_s
        gap = 3.0
        for k, s in enumerate(segs):
            n = int(round(s.dur * self.fs))
            i0 = int(round(t * self.fs))
            self.items.append((i0, i0 + n, synth.make_source(s, self.fs, ref, 1)[0], n))
            t += s.dur + gap
        self.drop_i = int(round(self.pre_s * self.fs))
        self.total = int(round((t + self.tail_s) * self.fs))
        self.nfade = max(2, int(round(synth.FADE_S * self.fs)))
        self._zi = None
        self._lp = (0.55,)

    def track_start_s(self, k=0):
        return self.items[k][0] / float(self.fs)

    def read(self, n):
        fs = self.fs
        i0, i1 = self.pos, self.pos + n
        self.pos = i1
        t = np.arange(i0, i1) / float(fs)
        x = self.rng.standard_normal((n, 2)) * self.chain
        if self.hum > 0:
            h = self.hum * (np.sin(2 * math.pi * self.mains * t) + 0.5 * np.sin(2 * math.pi * 2 * self.mains * t + 0.7))
            x += h[:, None] * np.array([1.0, 0.8])
        # after the drop: the groove noise (slightly coloured) and the impact
        if i1 > self.drop_i:
            g = self.rng.standard_normal((n, 2)) * self.groove
            if self._zi is None:
                self._zi = np.zeros((1, 2))
            from scipy import signal
            g, self._zi = signal.lfilter([1 - self._lp[0]], [1, -self._lp[0]], g, axis=0, zi=self._zi * 1.0)
            post = (np.arange(i0, i1) >= self.drop_i)[:, None]
            x += g * post * 2.0
            x += self.synth.drop_signal(fs, i0, i1, self.pre_s) * 0.6
        for (a, b, render, nn) in self.items:
            lo, hi = max(i0, a), min(i1, b)
            if hi <= lo:
                continue
            y = render(lo - a, hi - a)
            k = np.arange(lo - a, hi - a)
            w = np.ones(len(k))
            w = np.minimum(w, 0.5 - 0.5 * np.cos(math.pi * (np.minimum(k, self.nfade) + 0.5) / self.nfade))
            kk = (nn - k)
            w = np.minimum(w, 0.5 - 0.5 * np.cos(math.pi * (np.minimum(kk, self.nfade) - 0.5) / self.nfade))
            x[lo - i0:hi - i0] += y * w[:, None]
        return x * self.gain


@dataclass
class FakeDevice:
    name: str
    hostapi: str = tl("Simulated")
    max_in: int = 2
    rates: tuple = (44100, 48000, 96000, 192000)
    formats: tuple = ("16", "24", "32f")
    plugged: bool = True


class FakeBackend(Backend):
    """A simulated ADC. `speed` > 1 speeds up the “real time” (tests). Devices can be plugged/unplugged while running (`set_plugged`)."""
    kind = "fake"

    def __init__(self, devices=None, speed=1.0, lp_id="ap", track_no=9, **tape_kw):
        self.devices = devices if devices is not None else [FakeDevice(tl("Simulated ADC (Test LP)")),
                                                            FakeDevice(tl("Simulated ADC - 48 kHz only"), max_in=4, rates=(48000,), formats=("16", "24"))]
        self.speed = float(speed)
        self.lp_id, self.track_no = lp_id, track_no
        self.tape_kw = tape_kw
        self.refresh_count = 0
        self.streams = []

    def set_plugged(self, name, on):
        for d in self.devices:
            if d.name == name:
                d.plugged = bool(on)

    def list_devices(self):
        return [DeviceInfo(d.name, d.hostapi, i, d.max_in, 48000.0) for i, d in enumerate(self.devices) if d.plugged]

    def refresh(self):
        self.refresh_count += 1
        return self.list_devices()

    def _dev(self, dev):
        for d in self.devices:
            if d.name == dev.name:
                return d
        raise BackendError(tl("The device %s does not exist") % dev.name)

    def probe(self, dev):
        d = self._dev(dev)
        return Caps({int(fs): [f for f in FORMATS if f in d.formats] for fs in d.rates})

    def open_stream(self, dev, fs, fmt, pair, callback, error_cb=None, blocksize=0):
        d = self._dev(dev)
        if not d.plugged:
            raise BackendError(tl("The device %s is not connected") % dev.name)
        if int(fs) not in d.rates or fmt not in d.formats:
            raise BackendError(tl("The device %s does not support %d Hz / %s") % (dev.name, fs, FORMAT_LABEL[fmt]))
        tape = TapeSource(fs, self.lp_id, self.track_no, **self.tape_kw)
        st = FakeStream(self, d, tape, fmt, callback, error_cb, int(blocksize) or 1024)
        self.streams.append(st)
        return st


class FakeStream:
    def __init__(self, backend, dev, tape, fmt, callback, error_cb, blocksize):
        self.backend, self.dev, self.tape, self.fmt = backend, dev, tape, fmt
        self.callback, self.error_cb, self.blocksize = callback, error_cb, blocksize
        self.running = False
        self.th = None
        self.fail_at = None            # (time in the stream [s]) - a simulation of a sudden disconnection

    def start(self):
        self.running = True
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def _run(self):
        fs = self.tape.fs
        t0 = time.perf_counter()
        n_done = 0
        while self.running:
            if not self.dev.plugged or (self.fail_at is not None and n_done / fs >= self.fail_at):
                self.running = False
                if self.error_cb:
                    self.error_cb(tl("The stream from the device ended unexpectedly (ADC disconnected?)."))
                return
            x = quantize(self.tape.read(self.blocksize), self.fmt)
            n_done += self.blocksize
            try:
                self.callback(x, "")
            except Exception:
                pass
            due = t0 + n_done / float(fs) / self.backend.speed
            dt = due - time.perf_counter()
            if dt > 0:
                time.sleep(dt)

    def stop(self):
        self.running = False
        if self.th is not None and self.th is not threading.current_thread():
            self.th.join(timeout=2.0)

    def close(self):
        self.stop()


def make_backend(fake=False, **kw):
    return FakeBackend(**kw) if fake else SoundDeviceBackend()
