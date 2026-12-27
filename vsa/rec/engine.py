"""Recording engine: the stream from the ADC → digital gain → meters, memory for the views, writing to disk.

States: idle (stream closed - the list of ADCs can be browsed then) → monitor (the stream runs, meters and oscilloscope, nothing is written)
→ recording (writing, history of the waveform/spectrogram, tracking of noise and activity) ↔ paused (the meters run, writing stands still).

The ADC gain cannot be set through PortAudio (it is a property of the hardware/driver), so the main DIGITAL gain + per channel (trim) is here,
applied before the meters, the analysis and the writing. At 0 dB the samples do not change even by a bit.
"""
from ..i18n import tl
import datetime
import json
import os
import queue
import threading
import time

import numpy as np

from . import dsp, spool
from .backend import BackendError, FORMAT_LABEL, FORMAT_BITS

RING_S = 45.0
ENV_BIN = 512
SESSION_EXT = ".vsa.json"


class RecordingInfo(dict):
    """Result of a recording: path, fs, fmt, frames, duration, started, device, gain, onset_s, drop_s, events, noise (summary)."""


class Session:
    """Everything that arises during one recording."""

    def __init__(self, fs, fmt, path, container):
        self.fs, self.fmt, self.path, self.container = int(fs), fmt, path, container
        self.writer = spool.WavWriter(path, fs, 2, fmt) if path else None
        self.env = dsp.Envelope(fs, ENV_BIN)
        self.bands = {b: dsp.BandSpec(b, fs) for b in ("low", "main", "high")}
        self.noise = dsp.NoiseTracker(fs)
        self.activity = dsp.Activity(fs)
        self.frames = 0
        self.started = datetime.datetime.now()
        self._last_flush = time.monotonic()


class Recorder:
    def __init__(self, backend):
        self.backend = backend
        self.lock = threading.RLock()
        self.state = "idle"
        self.stream = None
        self.dev = None
        self.fs = 0
        self.fmt = "24"
        self.pair = (0, 1)
        self.gains_db = dict(master=0.0, l=0.0, r=0.0)
        self._lin = np.ones(2)
        self.q = queue.Queue(maxsize=3000)
        self.events = []                  # [(time, level, text)] - waiting for the GUI
        self.error = ""
        self.meter = None
        self.ring = None
        self.session = None
        self.monitor_frames = 0
        self.adc_clips = np.zeros(2, dtype=np.int64)
        self.dropped = 0
        self.xruns = 0
        self._pump = None
        self._run = False
        self.on_block = None              # optional: called after a block is processed (tests)
        self.last_session = None
        self.aborted = None

    # ------------------------------------------------------------------------------ gain
    def set_gain(self, master=None, l=None, r=None):
        with self.lock:
            if master is not None:
                self.gains_db["master"] = float(master)
            if l is not None:
                self.gains_db["l"] = float(l)
            if r is not None:
                self.gains_db["r"] = float(r)
            m = self.gains_db["master"]
            self._lin = np.array([10 ** ((m + self.gains_db["l"]) / 20.0), 10 ** ((m + self.gains_db["r"]) / 20.0)])

    def _unity(self):
        return bool(np.all(self._lin == 1.0))

    # ------------------------------------------------------------------------------ stream
    def _open(self, dev, fs, fmt, pair):
        self.error = ""
        self.dev, self.fs, self.fmt, self.pair = dev, int(fs), fmt, tuple(pair)
        self.meter = dsp.Meter(fs)
        self.ring = dsp.Ring(RING_S, fs)
        self.adc_clips[:] = 0
        self.dropped = self.xruns = 0
        self.monitor_frames = 0
        while not self.q.empty():
            try:
                self.q.get_nowait()
            except queue.Empty:
                break
        self.stream = self.backend.open_stream(dev, int(fs), fmt, self.pair, self._callback, self._stream_error, blocksize=0)
        self._run = True
        self._pump = threading.Thread(target=self._pump_loop, daemon=True)
        self._pump.start()
        self.stream.start()

    def _callback(self, block, status):
        if status:
            self.xruns += 1
        try:
            self.q.put_nowait(block)
        except queue.Full:
            self.dropped += 1

    def _stream_error(self, msg):
        self.events.append((time.time(), "error", msg))
        self.error = msg
        self.q.put(None)

    def start_monitor(self, dev, fs, fmt, pair):
        with self.lock:
            if self.state != "idle":
                return
            self._open(dev, fs, fmt, pair)
            self.state = "monitor"

    def stop_monitor(self):
        with self.lock:
            if self.state != "monitor":
                return
            self.state = "stopping"
        self._close_stream()
        with self.lock:
            self.state = "idle"

    def _close_stream(self):
        """Closes the stream and stops processing. Do not call while holding the lock (the processing needs it while it finishes)."""
        self._run = False
        st, self.stream = self.stream, None
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:
                pass
        self.q.put(None)
        p = self._pump
        if p is not None and p is not threading.current_thread():
            p.join(timeout=3.0)
        self._pump = None

    # ------------------------------------------------------------------------------ recording
    def start_recording(self, path, dev=None, fs=None, fmt=None, pair=None, container="wav"):
        """Starts writing to `path` (WAV; FLAC is converted after the end). If the stream is not running yet, it opens it."""
        with self.lock:
            if self.state in ("recording", "paused"):
                return
            if self.state == "idle":
                self._open(dev, fs, fmt, pair)
            if path:
                d = os.path.dirname(os.path.abspath(path))
                os.makedirs(d, exist_ok=True)
            wav = None if not path else (path if container == "wav" else os.path.splitext(path)[0] + ".rec.wav")
            self.session = Session(self.fs, self.fmt, wav, container)
            self.session.final_path = path
            self.session.gain_start = dict(self.gains_db)
            self.state = "recording"

    def pause(self):
        with self.lock:
            if self.state == "recording":
                self.state = "paused"

    def resume(self):
        with self.lock:
            if self.state == "paused":
                self.state = "recording"

    def stop_recording(self, meta=None, close=True):
        """Ends writing, completes the header, possibly converts to FLAC and writes the file with the summary. Returns RecordingInfo."""
        with self.lock:
            if self.state not in ("recording", "paused") or self.session is None:
                return None
            s = self.session
            self.session = None                  # from now on nothing is written (the block processing holds this lock)
            self.state = "stopping" if close else "monitor"
        if close:
            self._close_stream()
            with self.lock:
                self.state = "idle"
        try:
            if s.writer is not None:
                s.writer.close()
        except Exception:
            pass
        info = self._finish(s, meta or {})
        self.last_session = s
        return info

    def _finish(self, s, meta):
        final = s.final_path
        wav = s.path
        if not final:
            return RecordingInfo(path="", fs=s.fs, fmt=s.fmt, frames=s.frames, duration=s.frames / float(s.fs), container=s.container, onset_s=s.activity.onset_s(),
                                 drop_s=s.noise.drop_time_s, noise=self.noise_levels(s), **(meta or {}))
        if s.container == "flac" and s.frames > 0:
            rd = spool.open_reader(wav)
            try:
                spool.export(rd, [(0, rd.frames)], final, "flac", s.fmt)
            finally:
                rd.close()
            try:
                os.remove(wav)
            except OSError:
                pass
        elif s.container == "flac":
            final = wav
        nz = self.noise_levels(s)
        info = RecordingInfo(path=final, fs=s.fs, fmt=s.fmt, fmt_label=FORMAT_LABEL[s.fmt], frames=s.frames, duration=s.frames / float(s.fs),
                             started=s.started.isoformat(timespec="seconds"), device=self.dev.name if self.dev else "", hostapi=self.dev.hostapi if self.dev else "",
                             pair=list(self.pair), gain_db=dict(self.gains_db), onset_s=s.activity.onset_s(), signal_end_s=s.activity.end_s(), drop_s=s.noise.drop_time_s,
                             xruns=int(self.xruns), dropped_blocks=int(self.dropped), adc_clips=[int(v) for v in self.adc_clips],
                             noise=nz, container=s.container)
        info.update(meta)
        try:
            with open(final + SESSION_EXT, "w", encoding="utf-8") as f:
                json.dump(dict(info), f, ensure_ascii=False, indent=1, default=str)
        except OSError:
            pass
        return info

    def noise_levels(self, s=None):
        s = s or self.session
        if s is None:
            return {}
        out = s.noise.levels()
        out["now_db"] = [float(v) for v in s.noise.now_db()]
        return out

    # ------------------------------------------------------------------------------ pump
    def _pump_loop(self):
        while self._run:
            try:
                blk = self.q.get(timeout=0.2)
            except queue.Empty:
                continue
            if blk is None:
                if not self._run:
                    return
                self._on_error()
                return
            try:
                self._process(blk)
            except Exception as e:
                self.events.append((time.time(), "error", tl("Processing error: %s") % e))

    def _on_error(self):
        """The stream failed (e.g. a disconnected ADC): ends writing and returns to the idle state."""
        with self.lock:
            s = self.session
            self.session = None
            self.state = "idle"
            self._run = False
            st, self.stream = self.stream, None
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:
                pass
        if s is not None:
            try:
                if s.writer is not None:
                    s.writer.close()
            except Exception:
                pass
            self.aborted = self._finish(s, dict(aborted=True, error=self.error))
            self.events.append((time.time(), "recording_aborted", tl("Recording was interrupted: %s The recording so far is saved.") % self.error))
            self.last_session = s

    def _process(self, raw):
        with self.lock:
            if raw.ndim != 2 or raw.shape[0] == 0:
                return
            a = np.abs(raw)
            self.adc_clips += (a >= 0.9995).sum(axis=0)
            x = raw if self._unity() else np.clip(raw * self._lin.astype(raw.dtype), -1.0, 1.0)
            self.meter.push(x)
            self.ring.push(x)
            self.monitor_frames += x.shape[0]
            s = self.session
            if self.state == "recording" and s is not None:
                if s.writer is not None:
                    s.writer.write(x)
                    if time.monotonic() - s._last_flush > 1.0:
                        s.writer.flush()
                        s._last_flush = time.monotonic()
                xf = x.astype(np.float32, copy=False)
                s.env.push(xf)
                for b in s.bands.values():
                    b.push(xf)
                s.noise.push(xf)
                s.activity.push(xf)
                s.frames += x.shape[0]
        if self.on_block is not None:
            self.on_block(self)

    # ------------------------------------------------------------------------------ reading for the GUI
    def snapshot(self):
        with self.lock:
            s = self.session
            d = dict(state=self.state, fs=self.fs, fmt=self.fmt, adc_clips=self.adc_clips.copy(), dropped=self.dropped, xruns=self.xruns,
                     frames=s.frames if s else 0, seconds=(s.frames / float(self.fs)) if (s and self.fs) else 0.0,
                     monitor_s=(self.monitor_frames / float(self.fs)) if self.fs else 0.0)
            if self.meter is not None:
                d["meter"] = self.meter.snapshot()
            return d

    def reset_peaks(self):
        with self.lock:
            if self.meter is not None:
                self.meter.reset_peaks()
            self.adc_clips[:] = 0

    def time_now(self):
        """Time [s] in the display axis: while recording from the start of the recording, otherwise from the opening of the stream."""
        with self.lock:
            if self.session is not None:
                return self.session.frames / float(self.fs)
            return self.monitor_frames / float(self.fs) if self.fs else 0.0

    def wave_view(self, span, npix, trigger=False):
        """Waveform for display. `span` = None (the whole recording) or the number of seconds from the end. Returns dict(t0, t1, mn, mx, raw:bool) - mn/mx (k, 2)."""
        with self.lock:
            if self.ring is None:
                return None
            s = self.session
            tnow = self.time_now()
            fs = self.fs
            if span is None:
                if s is None:
                    return None
                mn, mx = s.env.get(0, s.env.frames, npix)
                return dict(t0=0.0, t1=max(tnow, 1e-6), mn=mn, mx=mx, raw=False)
            n = int(span * fs)
            if s is not None:
                n = max(1, min(n, s.frames))
            use_raw = (n / float(max(npix, 1)) < ENV_BIN * 2) or s is None
            if use_raw and n <= self.ring.cap:
                if trigger and span <= 0.3:
                    seg = self.ring.last(min(2 * n, self.ring.cap))
                    if len(seg) > n:
                        c = seg[:len(seg) - n, 0]
                        z = np.flatnonzero((seg[:len(seg) - n - 1, 0] < 0) & (seg[1:len(seg) - n, 0] >= 0))
                        i0 = int(z[0]) + 1 if z.size else len(seg) - n
                        seg = seg[i0:i0 + n]
                        mn, mx = dsp.minmax_cols(seg, npix)
                        return dict(t0=0.0, t1=n / float(fs), mn=mn, mx=mx, raw=True, rel=True)
                seg = self.ring.last(n)
                mn, mx = dsp.minmax_cols(seg, npix)
                t1 = tnow
                return dict(t0=t1 - len(seg) / float(fs), t1=t1, mn=mn, mx=mx, raw=True)
            if s is None:
                return None
            i1 = s.env.frames
            i0 = max(0, i1 - n)
            mn, mx = s.env.get(i0, i1, npix)
            return dict(t0=i0 / float(fs), t1=i1 / float(fs), mn=mn, mx=mx, raw=False)

    def spec_view(self, band, span, npix):
        """Spectrogram of a band: dict(t0, t1, img (k, rows) uint8, freqs, edges, available, reason, label)."""
        with self.lock:
            s = self.session
            if s is None:
                return None
            b = s.bands[band]
            if not b.available:
                return dict(available=False, reason=b.reason, label=b.label)
            n = b.store.n
            if span is None:
                c0 = 0
            else:
                c0 = max(0, n - int(span * b.col_rate))
            img = b.store.view(c0, n, npix).copy()
            t0 = c0 / b.col_rate
            t1 = max(n / b.col_rate, t0 + 1e-6)
            return dict(available=True, t0=t0, t1=t1, img=img, freqs=b.freqs, edges=b.edges, label=b.label, band=band,
                        lag_s=(b.N / b.fs_d) / 2.0, col_rate=b.col_rate)

    def set_spec_channel(self, ch):
        with self.lock:
            if self.session is not None:
                for b in self.session.bands.values():
                    b.ch = ch

    def spectrum_input(self, n):
        with self.lock:
            return None if self.ring is None else self.ring.last(n)

    def analysis_window(self, seconds):
        with self.lock:
            return None if self.ring is None else self.ring.last(int(seconds * self.fs))

    def close(self):
        with self.lock:
            st = self.state
        if st in ("recording", "paused"):
            self.stop_recording()
        elif st == "monitor":
            self.stop_monitor()
