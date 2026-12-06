"""Headless PCM WAV input and output."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np


def _read_pcm_wav_float64(wav_path: Path) -> tuple[np.ndarray, int]:
    """Read a WAV file into a float64 array of shape (samples, channels) in [-1.0, 1.0]."""
    with wave.open(str(wav_path), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sample_rate = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if n_frames == 0 or n_channels == 0:
        return np.zeros((0, max(1, n_channels)), dtype=np.float64), sample_rate

    if sampwidth == 1:
        arr = np.frombuffer(raw, dtype=np.uint8).astype(np.float64)
        arr = (arr - 128.0) / 128.0
    elif sampwidth == 2:
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    elif sampwidth == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        signed = (
            b[:, 0].astype(np.int32)
            | (b[:, 1].astype(np.int32) << 8)
            | (b[:, 2].astype(np.int32) << 16)
        )
        mask = signed >= 0x800000
        signed = np.where(mask, signed - 0x1000000, signed)
        arr = signed.astype(np.float64) / 8388608.0
    elif sampwidth == 4:
        arr = np.frombuffer(raw, dtype="<i4").astype(np.float64) / 2147483648.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")

    samples = arr.reshape(-1, n_channels)
    return samples, sample_rate


def write_wav_pcm16(wav_path: Path, samples: np.ndarray, sample_rate: int) -> None:
    """Write a float64 array of shape (samples, channels) as 16-bit PCM WAV."""
    if samples.ndim == 1:
        samples = samples[:, None]
    clipped = np.clip(samples, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype("<i2")
    n_channels = pcm16.shape[1]

    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(n_channels)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm16.tobytes())



def read_wav_float64(wav_path):
    """Read PCM or IEEE float RIFF WAV without clipping overloads."""
    import wave
    try:
        return _read_pcm_wav_float64(wav_path)
    except wave.Error as exc:
        if str(exc) != "unknown format: 3":
            raise
    import struct
    import numpy as np
    from pathlib import Path
    with Path(wav_path).open("rb") as f:
        header = f.read(12)
        if len(header) != 12 or header[:4] != b"RIFF" or header[8:] != b"WAVE":
            raise wave.Error("unsupported float WAV container")
        end = 8 + struct.unpack_from("<I", header, 4)[0]
        if end > Path(wav_path).stat().st_size:
            raise wave.Error("truncated RIFF WAV")
        fmt = None
        data = None
        while f.tell() + 8 <= end:
            tag, size = struct.unpack("<4sI", f.read(8))
            start = f.tell()
            if start + size > end:
                raise wave.Error("truncated WAV chunk")
            if tag == b"fmt ":
                if size < 16:
                    raise wave.Error("invalid WAV format chunk")
                fmt = struct.unpack("<HHIIHH", f.read(16))
            elif tag == b"data":
                if data is not None:
                    raise wave.Error("multiple WAV data chunks unsupported")
                data = (start, size)
            f.seek(start + size + (size & 1))
        if fmt is None or data is None:
            raise wave.Error("missing WAV format or data")
        code, channels, rate, byte_rate, align, bits = fmt
        if code != 3 or bits not in (32, 64) or channels < 1 or rate < 1 or align != channels * (bits // 8) or byte_rate != rate * align or data[1] % align:
            raise wave.Error("invalid IEEE float WAV format")
        f.seek(data[0]); raw = f.read(data[1])
        if len(raw) != data[1]:
            raise wave.Error("truncated WAV samples")
    samples = np.frombuffer(raw, dtype="<f4" if bits == 32 else "<f8").astype(np.float64).reshape(-1, channels)
    if not np.isfinite(samples).all():
        raise wave.Error("non-finite IEEE float WAV samples")
    return samples, rate
