"""Loading audio: WAV (own reader) and FLAC/AIFF/OGG (via the soundfile library), with reading in parts.

AudioSource makes it possible to go through a large file (a whole LP side, even >1 GB) in blocks without loading all of it into memory
and to cut individual tracks out of it as an ordinary Audio object.
"""
from .i18n import tl
import os
import numpy as np
from .model import Audio
from . import wavio
from .wavio import WavError

AUDIO_EXTS = (".wav", ".wave", ".flac", ".aif", ".aiff", ".ogg")
FILETYPES = [(tl("Audio files (WAV, FLAC)"), "*.wav *.WAV *.flac *.FLAC *.wave"), ("WAV", "*.wav *.WAV"), ("FLAC", "*.flac *.FLAC"),
             (tl("All files"), "*.*")]


def _sf():
    try:
        import soundfile as sf
        return sf
    except Exception:
        return None


class AudioSource:
    """Audio source in blocks. `stretch` (>1, e.g. 1.35 for a recording from 45 rpm): the audio is taken as stretched in time - the samples stay
    the same, but `fs` is “virtual” (file_fs / stretch), so a 1 kHz tone from a 33⅓ LP played at 45 rpm (1.35 kHz in the file) is 1 kHz again,
    the lengths of the tracks correspond to 33⅓ and the sample indices do not change (no resampling, no loss)."""

    def __init__(self, path, stretch=1.0, comp_eq="riaa"):
        self.path = str(path)
        self.stretch = float(stretch) if stretch else 1.0
        self.comp_eq = comp_eq                                   # phono preamp curve for the correction at stretch ≠ 1 (riaa | none)
        if not os.path.isfile(self.path):
            raise WavError(tl("The file does not exist: %s") % self.path)
        with open(self.path, "rb") as f:
            magic = f.read(12)
        self._sf = None
        self._h = None
        if magic[:4] in (b"RIFF", b"RF64") and magic[8:12] == b"WAVE":
            self._h = wavio.parse_header(self.path)
            self.fs, self.channels, self.bits = self._h["fs"], self._h["ch"], self._h["bits"]
            self.nframes = self._h["nframes"]
            self.fmt = "float" if self._h["tag"] == 3 else "PCM"
        else:
            kind = "FLAC" if magic[:4] == b"fLaC" else "audio"
            sf = _sf()
            if sf is None:
                raise WavError(tl("Reading %s files requires the library 'soundfile' (command: pip install soundfile). WAV files also work without it.") % kind)
            try:
                self._sf = sf.SoundFile(self.path)
            except Exception as e:
                raise WavError(tl("The file could not be opened as audio (%s). Supported: WAV, FLAC. Detail: %s") % (kind, e))
            self.fs, self.channels, self.nframes = int(self._sf.samplerate), int(self._sf.channels), int(self._sf.frames)
            sub = (self._sf.subtype or "").upper()
            self.bits = 24 if "24" in sub else 16 if "16" in sub else 32 if "32" in sub else 20 if "20" in sub else 8 if "8" in sub else 16
            self.fmt = self._sf.format or "FLAC"
        if self.nframes <= 0:
            raise WavError(tl("The file contains no audio data."))
        self.file_fs = self.fs                                   # real sampling rate of the file
        if self.stretch != 1.0:
            self.fs = self.file_fs / self.stretch                # virtual (stretched) sampling rate
            if abs(self.fs - round(self.fs)) < 1e-9 * self.fs:    # 97200/1.35 = 72000.00000000001 -> 72000 (rounding would shift the FFT bin boundaries by 1)
                self.fs = float(round(self.fs))

    @property
    def duration(self):
        return self.nframes / float(self.fs)

    def read(self, i0=0, i1=None):
        """Frames [i0, i1) as float32 (n, ch)."""
        i1 = self.nframes if i1 is None else min(int(i1), self.nframes)
        i0 = max(0, int(i0))
        if self._h is not None:
            return wavio.read_frames(self.path, self._h, i0, i1)
        self._sf.seek(i0)
        return self._sf.read(max(0, i1 - i0), dtype="float32", always_2d=True)

    def blocks(self, size):
        """Generator of (start, array) in blocks of `size` frames."""
        for i0 in range(0, self.nframes, size):
            yield i0, self.read(i0, min(i0 + size, self.nframes))

    def cut(self, i0, i1):
        """Cuts out a section as Audio (path stays the path of the original file)."""
        return Audio(x=self.read(i0, i1), fs=self.fs, bits=self.bits, path=self.path, fmt=self.fmt, stretch=self.stretch)

    def close(self):
        if self._sf is not None:
            try:
                self._sf.close()
            except Exception:
                pass
            self._sf = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def read_audio(path, stretch=1.0) -> Audio:
    """Loads the whole file (WAV or FLAC) as Audio (`stretch` - see AudioSource)."""
    with AudioSource(path, stretch) as src:
        a = src.cut(0, src.nframes)
    return a
