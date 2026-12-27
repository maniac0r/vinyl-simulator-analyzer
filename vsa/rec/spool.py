"""Writing the recording to disk, reading sections and simple editing.

`WavWriter` writes the WAV continuously (PCM 16/24/32 or float 32) and regularly corrects the header with the size of the data, so even after a crash of the program
a usable file stays (even without a repair our reader `wavio` and Audacity open it). `open_reader` reads sections of WAV and FLAC. `SegmentList` is a non-destructive edit:
a list of kept sections of the original file; `export` writes them one after another to a new WAV/FLAC (in blocks, without loading the whole recording into memory).
"""
from ..i18n import tl
import os
import struct

import numpy as np

from .. import wavio

BLOCK = 1 << 18


def _bits_tag(fmt):
    return {"16": (16, 1), "24": (24, 1), "32": (32, 1), "32f": (32, 3)}[fmt]


class WavWriter:
    def __init__(self, path, fs, nch=2, fmt="24"):
        self.path, self.fs, self.nch, self.fmt = str(path), int(fs), int(nch), fmt
        self.bits, self.tag = _bits_tag(fmt)
        self.frames = 0
        self._f = open(self.path, "wb")
        self._f.write(self._header(0))
        self._f.flush()

    def _header(self, nbytes):
        ba = self.nch * self.bits // 8
        h = b"RIFF" + struct.pack("<I", min(36 + nbytes, 0xFFFFFFFF)) + b"WAVE"
        h += b"fmt " + struct.pack("<IHHIIHH", 16, self.tag, self.nch, self.fs, self.fs * ba, ba, self.bits)
        h += b"data" + struct.pack("<I", min(nbytes, 0xFFFFFFFF))
        return h

    def write(self, x):
        from .backend import encode_pcm
        x = np.asarray(x)
        if x.ndim == 1:
            x = x[:, None]
        self._f.write(encode_pcm(x, self.fmt))
        self.frames += x.shape[0]

    def flush(self):
        """Writes the buffer and corrects the size of the data in the header (the file is then complete even after a crash)."""
        if self._f is None:
            return
        nbytes = self.frames * self.nch * self.bits // 8
        pos = self._f.tell()
        self._f.seek(0)
        self._f.write(self._header(nbytes))
        self._f.seek(pos)
        self._f.flush()

    def close(self):
        if self._f is None:
            return
        self.flush()
        self._f.close()
        self._f = None
        return self.path


class Reader:
    """Reading sections from a WAV file (our own reader) or FLAC (soundfile). `read(a, b)` → float32 (n, ch)."""

    def __init__(self, path):
        self.path = str(path)
        self.kind = "flac" if self.path.lower().endswith((".flac", ".fla")) else "wav"
        if self.kind == "wav":
            self.h = wavio.parse_header(self.path)
            self.fs, self.nch, self.frames, self.bits = self.h["fs"], self.h["ch"], self.h["nframes"], self.h["bits"]
            self.fmt = "32f" if self.h["tag"] == 3 else str(self.bits)
        else:
            import soundfile as sf
            self._sf = sf.SoundFile(self.path)
            self.fs, self.nch, self.frames = self._sf.samplerate, self._sf.channels, self._sf.frames
            sub = self._sf.subtype
            self.bits = 24 if "24" in sub else 16 if "16" in sub else 32
            self.fmt = str(self.bits)

    def refresh(self):
        """With a file that is still being written: reads the number of samples from the header again."""
        if self.kind == "wav":
            self.h = wavio.parse_header(self.path)
            self.frames = self.h["nframes"]
        return self.frames

    def read(self, a, b):
        a, b = max(0, int(a)), min(int(b), self.frames)
        if b <= a:
            return np.zeros((0, self.nch), dtype=np.float32)
        if self.kind == "wav":
            return wavio.read_frames(self.path, self.h, a, b).astype(np.float32, copy=False)
        self._sf.seek(a)
        return self._sf.read(b - a, dtype="float32", always_2d=True)

    def close(self):
        if self.kind == "flac":
            try:
                self._sf.close()
            except Exception:
                pass


def open_reader(path):
    return Reader(path)


class SegmentList:
    """Kept sections of the source [(a, b), …] in the playback order; the “virtual” axis is their concatenation. An edit = cutting out a section in the virtual axis."""

    def __init__(self, n):
        self.n = int(n)
        self.ranges = [(0, int(n))]
        self._undo = []

    @property
    def total(self):
        return sum(b - a for a, b in self.ranges)

    def edited(self):
        return self.ranges != [(0, self.n)]

    def cut(self, v0, v1):
        """Cuts out the virtual section [v0, v1). Returns the number of cut out samples."""
        v0, v1 = max(0, int(v0)), min(self.total, int(v1))
        if v1 <= v0:
            return 0
        self._undo.append(list(self.ranges))
        out, pos = [], 0
        for a, b in self.ranges:
            ln = b - a
            lo, hi = pos, pos + ln
            if hi <= v0 or lo >= v1:
                out.append((a, b))
            else:
                if v0 > lo:
                    out.append((a, a + (v0 - lo)))
                if v1 < hi:
                    out.append((a + (v1 - lo), b))
            pos = hi
        self.ranges = [(a, b) for a, b in out if b > a]
        return v1 - v0

    def undo(self):
        if not self._undo:
            return False
        self.ranges = self._undo.pop()
        return True

    def source_ranges(self, v0, v1):
        """Virtual section [v0, v1) → a list of sections of the source."""
        v0, v1 = max(0, int(v0)), min(self.total, int(v1))
        out, pos = [], 0
        for a, b in self.ranges:
            ln = b - a
            lo, hi = max(v0, pos), min(v1, pos + ln)
            if hi > lo:
                out.append((a + lo - pos, a + hi - pos))
            pos += ln
        return out

    def seam_positions(self):
        """Virtual positions of the joints after editing (for display)."""
        out, pos = [], 0
        for a, b in self.ranges[:-1]:
            pos += b - a
            out.append(pos)
        return out


def default_name(prefix="Recording", ext="wav", t=None):
    import datetime
    t = t or datetime.datetime.now()
    return "%s_%s.%s" % (prefix, t.strftime("%Y%m%d-%H%M%S"), ext)


def export(reader, ranges, out_path, container="wav", fmt=None, progress=None, cancel=None):
    """Writes the sections `ranges` [(a, b)…] from the source `reader` one after another into a new file (WAV or FLAC). The writing goes to `.part` and is renamed when finished.
    FLAC supports 16 and 24 bit (32 bit is written as 24). Returns dict(path, frames, fs, fmt, container)."""
    out_path = str(out_path)
    tmp = out_path + ".part"
    fmt = fmt or reader.fmt
    total = sum(b - a for a, b in ranges)
    done = 0
    if container == "flac":
        import soundfile as sf
        if fmt in ("32", "32f"):
            fmt = "24"
        sub = "PCM_24" if fmt == "24" else "PCM_16"
        w = sf.SoundFile(tmp, "w", samplerate=reader.fs, channels=reader.nch, format="FLAC", subtype=sub)
        write, close = (lambda x: w.write(x)), w.close
    else:
        w = WavWriter(tmp, reader.fs, reader.nch, fmt)
        write, close = w.write, w.close
    try:
        for a, b in ranges:
            i = a
            while i < b:
                j = min(b, i + BLOCK)
                write(reader.read(i, j))
                done += j - i
                i = j
                if cancel is not None and cancel():
                    raise InterruptedError(tl("cancelled"))
                if progress is not None and total:
                    progress(done / float(total))
        close()
        os.replace(tmp, out_path)
    except BaseException:
        try:
            close()
        except Exception:
            pass
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return dict(path=out_path, frames=done, fs=reader.fs, fmt=fmt, container=container)
