"""Pure polyphony and simultaneous-onset geometry for the 3D viewport."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class PolyphonySpan:
    """Half-open time interval [start_sec, end_sec) with constant active note count."""

    start_sec: float
    end_sec: float
    active_count: int


@dataclass(frozen=True, slots=True)
class OnsetMarker:
    """An onset timestamp where two or more notes start simultaneously."""

    time_sec: float
    onset_count: int


def extract_polyphony_spans(
    notes: np.ndarray,
    *,
    visible_channels: tuple[bool, ...] | None = None,
) -> list[PolyphonySpan]:
    """Sweep positive-duration notes in seconds into piecewise-constant spans."""
    if len(notes) == 0:
        return []

    events: dict[float, int] = {}
    for note in notes:
        ch = int(note["channel"])
        if visible_channels is not None and (not 0 <= ch < len(visible_channels) or not visible_channels[ch]):
            continue
        dur = float(note["duration_sec"])
        if dur <= 0.0:
            continue
        start = float(note["start_sec"])
        end = start + dur
        events[start] = events.get(start, 0) + 1
        events[end] = events.get(end, 0) - 1

    if not events:
        return []

    times = sorted(events)
    spans: list[PolyphonySpan] = []
    active = 0
    prev_t = times[0]

    for t in times:
        if t > prev_t and active > 0:
            spans.append(PolyphonySpan(start_sec=prev_t, end_sec=t, active_count=active))
        active += events[t]
        prev_t = t

    return spans


def extract_simultaneous_onsets(
    notes: np.ndarray,
    *,
    visible_channels: tuple[bool, ...] | None = None,
    min_onsets: int = 2,
) -> list[OnsetMarker]:
    """Find onset timestamps with at least `min_onsets` simultaneous note starts."""
    if len(notes) == 0:
        return []

    counts: dict[float, int] = {}
    for note in notes:
        ch = int(note["channel"])
        if visible_channels is not None and (not 0 <= ch < len(visible_channels) or not visible_channels[ch]):
            continue
        t = float(note["start_sec"])
        counts[t] = counts.get(t, 0) + 1

    return [
        OnsetMarker(time_sec=t, onset_count=c)
        for t, c in sorted(counts.items())
        if c >= min_onsets
    ]