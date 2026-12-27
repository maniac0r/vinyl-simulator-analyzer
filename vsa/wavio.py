"""A minimal, robust WAV reader: PCM 8/16/24/32 bit, float 32/64, WAVE_FORMAT_EXTENSIBLE."""
from .i18n import tl
import struct
import numpy as np
from .model import Audio


class WavError(Exception):
    pass


def parse_header(path: str) -> dict:
    """Reads the WAV header and returns dict(tag, ch, fs, bits, bps, blockalign, data_off, nframes)."""
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[:4] not in (b"RIFF", b"RF64") or head[8:12] != b"WAVE":
            raise WavError(tl("The file is not a valid WAV (RIFF/WAVE)."))
        fmt = None
        data_off = data_len = None
        while True:
            hdr = f.read(8)
            if len(hdr) < 8:
                break
            cid, size = struct.unpack("<4sI", hdr)
            if cid == b"fmt ":
                fmt = f.read(size)
                if size & 1:
                    f.read(1)
            elif cid == b"data":
                data_off = f.tell()
                data_len = size
                break
            else:
                f.seek(size + (size & 1), 1)
        if fmt is None or data_off is None:
            raise WavError(tl("The WAV contains no 'fmt ' or 'data' chunk."))
        tag, ch, fs, _, blockalign, bits = struct.unpack("<HHIIHH", fmt[:16])
        if tag == 0xFFFE and len(fmt) >= 26:
            tag = struct.unpack("<H", fmt[24:26])[0]
        f.seek(0, 2)
        remaining = f.tell() - data_off
        if data_len == 0xFFFFFFFF or data_len > remaining or data_len == 0:
            data_len = remaining
    if ch < 1 or blockalign < 1:
        raise WavError(tl("Invalid WAV header."))
    bps = blockalign // ch
    return dict(tag=tag, ch=ch, fs=int(fs), bits=int(bits if bits else bps * 8), bps=bps, blockalign=blockalign,
                data_off=data_off, nframes=data_len // blockalign)


def read_frames(path: str, h: dict, start: int = 0, stop=None) -> np.ndarray:
    """Reads the frames [start, stop) as float32 (n, ch)."""
    stop = h["nframes"] if stop is None else min(int(stop), h["nframes"])
    start = max(0, int(start))
    nframes = max(0, stop - start)
    ba, ch = h["blockalign"], h["ch"]
    out = np.empty((nframes, ch), dtype=np.float32)
    with open(path, "rb") as f:
        f.seek(h["data_off"] + start * ba)
        chunk = 1 << 20
        done = 0
        while done < nframes:
            cnt = min(chunk, nframes - done)
            raw = f.read(cnt * ba)
            if len(raw) < cnt * ba:
                cnt = len(raw) // ba
                raw = raw[:cnt * ba]
                if cnt == 0:
                    break
            out[done:done + cnt] = _decode(raw, h["tag"], h["bps"], ch, cnt)
            done += cnt
    return out[:done]


def read_wav(path: str) -> Audio:
    h = parse_header(path)
    out = read_frames(path, h)
    fmt_name = "float" if h["tag"] == 3 else "PCM"
    return Audio(x=out, fs=h["fs"], bits=h["bits"], path=str(path), fmt=fmt_name)


def _decode(raw: bytes, tag: int, bps: int, ch: int, cnt: int) -> np.ndarray:
    if tag == 3:
        if bps == 4:
            a = np.frombuffer(raw, dtype="<f4")
        elif bps == 8:
            a = np.frombuffer(raw, dtype="<f8")
        else:
            raise WavError(tl("Unsupported float WAV."))
        return a.astype(np.float32).reshape(cnt, ch)
    if tag != 1:
        raise WavError(tl("Unsupported WAV format (supported: PCM and float)."))
    if bps == 2:
        a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif bps == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = (v ^ 0x800000) - 0x800000
        a = v.astype(np.float32) / 8388608.0
    elif bps == 4:
        a = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    elif bps == 1:
        a = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise WavError(tl("Unsupported bit depth: %d") % (bps * 8))
    return a.reshape(cnt, ch)


def write_wav24(path: str, x: np.ndarray, fs: int) -> None:
    """Writing a 24-bit PCM WAV (used by the generator of test signals)."""
    if x.ndim == 1:
        x = x[:, None]
    n, ch = x.shape
    v = np.clip(np.round(x * 8388607.0), -8388608, 8388607).astype(np.int32)
    b = np.empty((n, ch, 3), dtype=np.uint8)
    b[..., 0] = v & 0xFF
    b[..., 1] = (v >> 8) & 0xFF
    b[..., 2] = (v >> 16) & 0xFF
    data = b.tobytes()
    hdr = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE"
    hdr += b"fmt " + struct.pack("<IHHIIHH", 16, 1, ch, fs, fs * ch * 3, ch * 3, 24)
    hdr += b"data" + struct.pack("<I", len(data))
    with open(path, "wb") as f:
        f.write(hdr)
        f.write(data)
