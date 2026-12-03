"""Headless waveform measurements for acoustic diagnostics."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(slots=True)
class AcousticBlock:
    start_frame: int
    end_frame: int
    time_sec: float
    peak: float
    rms_total: float
    rms_low: float
    low_ratio: float | None


@dataclass(slots=True)
class AcousticMeasurement:
    sample_rate: int
    n_frames: int
    peak: float
    blocks: list[AcousticBlock]


def _lowpass_mono(mono: np.ndarray, sample_rate: int, cutoff_hz: float = 180.0) -> np.ndarray:
    if mono.size == 0:
        return mono
    rc = 1.0 / (2.0 * math.pi * max(10.0, min(cutoff_hz, sample_rate * 0.45)))
    dt = 1.0 / max(1, sample_rate)
    alpha = dt / (rc + dt)
    out = np.empty_like(mono, dtype=np.float64)
    y = 0.0
    for i in range(mono.size):
        y = y + alpha * (float(mono[i]) - y)
        out[i] = y
    return out


def measure_waveform(
    samples: np.ndarray,
    sample_rate: int,
) -> AcousticMeasurement | None:
    """Measure a waveform without musical or diagnostic context.

    The low_ratio field represents the existing low-pass RMS
    ratio, not a spectral energy fraction.
    """
    if sample_rate <= 0:
        return None

    arr = np.asarray(samples, dtype=np.float64)

    if arr.ndim == 1:
        arr = arr[:, None]

    if arr.shape[0] == 0 or arr.shape[1] == 0:
        return None

    n_frames = arr.shape[0]
    peak_all = float(np.max(np.abs(arr)))

    result = AcousticMeasurement(
        sample_rate=sample_rate,
        n_frames=n_frames,
        peak=peak_all,
        blocks=[],
    )

    # Preserve the existing near-silence short circuit.
    if peak_all < 1e-4:
        return result

    hop = max(1, sample_rate // 4)
    mono = np.mean(arr, axis=1)
    low_mono = _lowpass_mono(
        mono, sample_rate, cutoff_hz=180.0
    )

    for start_idx in range(0, n_frames, hop):

        end_idx = min(n_frames, start_idx + hop)
        block = arr[start_idx:end_idx]

        block_peak = float(np.max(np.abs(block)))

        m_seg = mono[start_idx:end_idx]
        l_seg = low_mono[start_idx:end_idx]

        rms_total = float(
            np.sqrt(np.mean(m_seg * m_seg))
        )

        rms_low = float(
            np.sqrt(np.mean(l_seg * l_seg))
        )

        low_ratio = None

        if rms_total > 0.03:
            low_ratio = rms_low / max(rms_total, 1e-9)

        result.blocks.append(AcousticBlock(
            start_frame=start_idx,
            end_frame=end_idx,
            time_sec=start_idx / sample_rate,
            peak=block_peak,
            rms_total=rms_total,
            rms_low=rms_low,
            low_ratio=low_ratio,
        ))

    return result
