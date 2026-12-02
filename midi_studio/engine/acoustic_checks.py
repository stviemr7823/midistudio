"""Tier 2 deterministic acoustic diagnostics over rendered audio buffers."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from midi_studio.engine.diagnostics import Diagnostic, coalesce_diagnostics
from midi_studio.engine.midi_reader import tick_to_seconds
from midi_studio.models import MidiDocument


def _sec_to_bar_1(sec: float, doc: Optional[MidiDocument]) -> int:
    """Map a timestamp in seconds to a 1-based bar number."""
    if doc is not None and doc.measure_map is not None:
        measure_map = doc.measure_map
        lo = 0
        hi = measure_map.bar_count

        # Binary search the measure boundaries in elapsed time.
        # This avoids rounding timestamps to adjacent MIDI ticks.
        while lo < hi:
            mid = (lo + hi) // 2

            boundary_sec = tick_to_seconds(
                measure_map.bar_start_tick(mid),
                doc.tempo_map,
                doc.ticks_per_beat,
            )

            if boundary_sec <= sec:
                lo = mid + 1
            else:
                hi = mid

        return max(1, min(lo, measure_map.bar_count))

    if doc is not None and len(doc.notes) > 0:
        starts = doc.notes["start_sec"]
        bars = doc.notes["bar"]
        idx = int(np.searchsorted(starts, sec, side="right")) - 1
        if idx >= 0:
            return int(bars[idx]) + 1
        return 1
    # Fallback ~2.0s per bar when no document context is passed
    return max(1, int(sec // 2.0) + 1)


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


def run_acoustic_checks(
    samples: np.ndarray,
    sample_rate: int,
    doc: Optional[MidiDocument] = None,
) -> list[Diagnostic]:
    """Run Tier 2 acoustic diagnostics on float64 samples of shape (N, C) or (N,)."""
    if sample_rate <= 0:
        return []

    arr = np.asarray(samples, dtype=np.float64)
    if arr.ndim == 1:
        arr = arr[:, None]
    if arr.shape[0] == 0 or arr.shape[1] == 0:
        return []

    n_frames = arr.shape[0]
    peak_all = float(np.max(np.abs(arr)))
    if peak_all < 1e-4:
        return coalesce_diagnostics([
            Diagnostic(
                rule_id="silent_render",
                tier="acoustic",
                severity="warning",
                channel=-1,
                bar_start=1,
                bar_end=_sec_to_bar_1(n_frames / sample_rate, doc),
                time_sec=0.0,
                summary=f"Rendered audio is near-silent (peak {20.0 * math.log10(max(peak_all, 1e-12)):.1f} dBFS)",
            )
        ])

    findings: list[Diagnostic] = []

    # Analyze in ~0.25s blocks for time/bar localization
    hop = max(1, sample_rate // 4)
    mono = np.mean(arr, axis=1)
    low_mono = _lowpass_mono(mono, sample_rate, cutoff_hz=180.0)

    for start_idx in range(0, n_frames, hop):
        end_idx = min(n_frames, start_idx + hop)
        block = arr[start_idx:end_idx]
        t_sec = start_idx / sample_rate
        bar_1 = _sec_to_bar_1(t_sec, doc)

        block_peak = float(np.max(np.abs(block)))
        if block_peak >= 0.999:
            findings.append(
                Diagnostic(
                    rule_id="sample_clipping",
                    tier="acoustic",
                    severity="error",
                    channel=-1,
                    bar_start=bar_1,
                    bar_end=bar_1,
                    time_sec=t_sec,
                    summary="Digital sample clipping detected (peak >= 0.0 dBFS)",
                )
            )
        elif block_peak >= 0.92:
            peak_db = 20.0 * math.log10(block_peak)
            findings.append(
                Diagnostic(
                    rule_id="near_clip_peak",
                    tier="acoustic",
                    severity="warning",
                    channel=-1,
                    bar_start=bar_1,
                    bar_end=bar_1,
                    time_sec=t_sec,
                    summary=f"High peak headroom margin ({peak_db:.1f} dBFS) near clipping",
                )
            )

        # Low-end buildup check (<180 Hz energy share vs total RMS)
        m_seg = mono[start_idx:end_idx]
        l_seg = low_mono[start_idx:end_idx]
        rms_total = float(np.sqrt(np.mean(m_seg * m_seg)))
        if rms_total > 0.03:
            rms_low = float(np.sqrt(np.mean(l_seg * l_seg)))
            low_ratio = rms_low / max(rms_total, 1e-9)
            if low_ratio > 0.78:
                findings.append(
                    Diagnostic(
                        rule_id="low_end_buildup",
                        tier="acoustic",
                        severity="warning",
                        channel=-1,
                        bar_start=bar_1,
                        bar_end=bar_1,
                        time_sec=t_sec,
                        summary=f"Heavy low-band energy (<180 Hz is {low_ratio * 100:.0f}% of RMS)",
                    )
                )

    return coalesce_diagnostics(findings)