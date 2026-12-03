"""Tier 2 deterministic acoustic diagnostics over rendered audio buffers."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from midi_studio.engine.diagnostics import Diagnostic, coalesce_diagnostics
from midi_studio.midi.source import tick_to_seconds
from midi_studio.models import MidiDocument
from midi_studio.audio.acoustic_measurement import (
    measure_waveform,
    _lowpass_mono,
)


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




def run_acoustic_checks(
    samples: np.ndarray,
    sample_rate: int,
    doc: Optional[MidiDocument] = None,
) -> list[Diagnostic]:
    """Run Tier 2 acoustic diagnostics on float64 samples of shape (N, C) or (N,)."""
    measurement = measure_waveform(samples, sample_rate)
    if measurement is None:
        return []

    n_frames = measurement.n_frames
    peak_all = measurement.peak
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

    for block in measurement.blocks:
        t_sec = block.time_sec
        bar_1 = _sec_to_bar_1(t_sec, doc)

        block_peak = block.peak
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

        # Existing low-pass RMS ratio diagnostic.
        if block.low_ratio is not None:
            low_ratio = block.low_ratio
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