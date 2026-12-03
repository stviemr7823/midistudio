"""Headless PCM WAV input and output."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np


def read_wav_float64(wav_path: Path) -> tuple[np.ndarray, int]:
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
