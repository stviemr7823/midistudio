"""Pure melodic qualification connector geometry for the 3D viewport."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np


@dataclass(frozen=True, slots=True)
class MelodicSegment:
    """A qualified consecutive single-note transition within one MIDI channel."""

    channel: int
    start_sec_a: float
    start_sec_b: float
    pitch_a: int
    pitch_b: int
    semitone_delta: int


def extract_qualified_segments(
    notes: np.ndarray,
    *,
    is_percussion: bool = False,
) -> list[MelodicSegment]:
    """Extract qualified consecutive transitions matching melodic_measurement rules.

    Input must belong to a single non-percussion channel.
    """
    if is_percussion or len(notes) < 2:
        return []

    channels = np.unique(notes["channel"])
    if len(channels) > 1:
        raise ValueError("Melodic segment extraction requires one channel")
    if int(channels[0]) == 9:
        return []

    positive_idx = np.flatnonzero(notes["duration_ticks"] > 0)
    if len(positive_idx) < 2:
        return []

    positive = notes[positive_idx]
    order = np.argsort(positive["start_tick"], kind="stable")
    ordered = positive[order]
    count = len(ordered)

    starts = [int(n["start_tick"]) for n in ordered]
    ends = [s + int(n["duration_ticks"]) for s, n in zip(starts, ordered)]
    pitches = [int(n["pitch"]) for n in ordered]
    start_secs = [float(n["start_sec"]) for n in ordered]
    ch = int(ordered[0]["channel"])

    overlapping = [False] * count
    furthest_end = -1
    for i in range(count):
        if starts[i] < furthest_end:
            overlapping[i] = True
        furthest_end = max(furthest_end, ends[i])

    for i in range(count - 1):
        if ends[i] > starts[i + 1]:
            overlapping[i] = True

    groups: list[list[int]] = []
    prev_start: int | None = None
    for i, s in enumerate(starts):
        if s != prev_start:
            groups.append([])
            prev_start = s
        groups[-1].append(i)

    segments: list[MelodicSegment] = []
    for edge in range(len(groups) - 1):
        left = groups[edge]
        right = groups[edge + 1]
        if len(left) != 1 or len(right) != 1:
            continue
        a = left[0]
        b = right[0]
        if overlapping[a] or overlapping[b]:
            continue
        delta = pitches[b] - pitches[a]
        segments.append(
            MelodicSegment(
                channel=ch,
                start_sec_a=start_secs[a],
                start_sec_b=start_secs[b],
                pitch_a=pitches[a],
                pitch_b=pitches[b],
                semitone_delta=delta,
            )
        )

    return segments


def visible_segments(
    segments: Iterable[MelodicSegment],
    *,
    playhead_sec: float,
    window_back_sec: float,
    window_ahead_sec: float,
) -> list[MelodicSegment]:
    """Filter segments overlapping [playhead - back, playhead + ahead]."""
    lo = playhead_sec - window_back_sec
    hi = playhead_sec + window_ahead_sec
    out: list[MelodicSegment] = []
    for seg in segments:
        if seg.start_sec_b >= lo and seg.start_sec_a <= hi:
            out.append(seg)
    return out