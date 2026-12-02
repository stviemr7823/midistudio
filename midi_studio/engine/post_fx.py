"""Parameterized non-destructive post-FX chain for rendered WAV audio."""

from __future__ import annotations

import math
import wave
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np


@dataclass(slots=True)
class PostFxParams:
    enabled: bool = True
    gain_db: float = 0.0
    low_shelf_hz: float = 140.0
    low_shelf_db: float = 0.0
    high_shelf_hz: float = 6500.0
    high_shelf_db: float = 0.0
    comp_threshold_db: float = -12.0
    comp_ratio: float = 1.0       # 1.0 = bypass compression
    reverb_mix: float = 0.0       # 0.0 .. 1.0
    reverb_decay_sec: float = 1.4

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PostFxParams":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid}
        return cls(**filtered)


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


def _apply_low_shelf(x: np.ndarray, sr: int, freq_hz: float, gain_db: float) -> np.ndarray:
    if abs(gain_db) < 1e-4 or freq_hz <= 1.0:
        return x
    linear_gain = 10.0 ** (gain_db / 20.0)
    rc = 1.0 / (2.0 * math.pi * min(freq_hz, sr * 0.45))
    dt = 1.0 / max(1, sr)
    alpha = dt / (rc + dt)

    y = np.empty_like(x)
    low = np.zeros((1, x.shape[1]), dtype=np.float64)
    for i in range(x.shape[0]):
        low[0] = low[0] + alpha * (x[i] - low[0])
        y[i] = x[i] + (linear_gain - 1.0) * low[0]
    return y


def _apply_high_shelf(x: np.ndarray, sr: int, freq_hz: float, gain_db: float) -> np.ndarray:
    if abs(gain_db) < 1e-4 or freq_hz <= 1.0:
        return x
    linear_gain = 10.0 ** (gain_db / 20.0)
    rc = 1.0 / (2.0 * math.pi * min(freq_hz, sr * 0.45))
    dt = 1.0 / max(1, sr)
    alpha = dt / (rc + dt)

    y = np.empty_like(x)
    low = np.zeros((1, x.shape[1]), dtype=np.float64)
    for i in range(x.shape[0]):
        low[0] = low[0] + alpha * (x[i] - low[0])
        high = x[i] - low[0]
        y[i] = x[i] + (linear_gain - 1.0) * high
    return y


def _apply_compressor(x: np.ndarray, sr: int, threshold_db: float, ratio: float) -> np.ndarray:
    if ratio <= 1.01 or x.shape[0] == 0:
        return x

    peak_env = np.max(np.abs(x), axis=1)
    att_coeff = math.exp(-1.0 / max(1.0, 0.005 * sr))
    rel_coeff = math.exp(-1.0 / max(1.0, 0.080 * sr))

    env = np.zeros_like(peak_env)
    cur = 0.0
    for i in range(len(peak_env)):
        v = float(peak_env[i])
        coeff = att_coeff if v > cur else rel_coeff
        cur = coeff * cur + (1.0 - coeff) * v
        env[i] = cur

    eps = 1e-9
    env_db = 20.0 * np.log10(np.maximum(env, eps))
    over_db = np.maximum(0.0, env_db - threshold_db)
    target_db = threshold_db + over_db / ratio
    gain_db = np.where(over_db > 0.0, target_db - env_db, 0.0)
    gain_lin = (10.0 ** (gain_db / 20.0))[:, None]
    return x * gain_lin


def _apply_simple_reverb(x: np.ndarray, sr: int, mix: float, decay_sec: float) -> np.ndarray:
    mix = max(0.0, min(1.0, mix))
    if mix <= 1e-4 or x.shape[0] == 0:
        return x

    decay = max(0.15, min(8.0, decay_sec))
    tail_samples = int(sr * min(decay, 4.0))
    wet_buf = np.zeros((x.shape[0] + tail_samples, x.shape[1]), dtype=np.float64)
    wet_buf[: x.shape[0]] = x

    # Comb-like taps across prime-ish delay offsets for a smooth room tail
    taps_ms = (29.7, 37.1, 43.3, 53.9)
    for idx, ms in enumerate(taps_ms):
        delay = max(1, int(sr * ms / 1000.0))
        # rt60 approximation: gain per delay = 10^(-3 * delay_sec / decay)
        delay_sec = delay / max(1, sr)
        fb = min(0.82, 10.0 ** (-3.0 * delay_sec / decay))
        sign = -1.0 if (idx % 2 == 1) else 1.0
        for i in range(delay, wet_buf.shape[0]):
            wet_buf[i] += sign * fb * wet_buf[i - delay]

    wet_out = wet_buf[: x.shape[0] + tail_samples] * 0.25
    dry_padded = np.zeros_like(wet_out)
    dry_padded[: x.shape[0]] = x
    return dry_padded * (1.0 - mix) + wet_out * mix


def apply_post_fx(samples: np.ndarray, sample_rate: int, params: PostFxParams) -> np.ndarray:
    """Apply PostFxParams non-destructively to a float64 (N, C) audio buffer."""
    out = np.array(samples, dtype=np.float64, copy=True)
    if out.ndim == 1:
        out = out[:, None]
    if not params.enabled or out.shape[0] == 0:
        return out

    if abs(params.gain_db) > 1e-4:
        out *= 10.0 ** (params.gain_db / 20.0)

    out = _apply_low_shelf(out, sample_rate, params.low_shelf_hz, params.low_shelf_db)
    out = _apply_high_shelf(out, sample_rate, params.high_shelf_hz, params.high_shelf_db)
    out = _apply_compressor(out, sample_rate, params.comp_threshold_db, params.comp_ratio)
    out = _apply_simple_reverb(out, sample_rate, params.reverb_mix, params.reverb_decay_sec)
    return out


def render_post_fx_wav(dry_wav_path: Path, out_wav_path: Path, params: PostFxParams) -> Path:
    """Read dry WAV, apply PostFxParams, and write a processed WAV file."""
    samples, sr = read_wav_float64(dry_wav_path)
    processed = apply_post_fx(samples, sr, params)
    write_wav_pcm16(out_wav_path, processed, sr)
    return out_wav_path