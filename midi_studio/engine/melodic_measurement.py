"""Qualified deterministic melodic interval measurement.

Measure successive pitch transitions in locally monophonic
portions of a single MIDI channel.

No transitions are manufactured across intervening
polyphonic material. Measurements do not infer musical
function, voice identity, phrase structure, or pitch spelling.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import numpy as np


class MelodicStatus(str, Enum):
    MEASURED = "MEASURED"
    PARTIAL = "PARTIAL"
    POLYPHONIC = "POLYPHONIC"
    PERCUSSION = "PERCUSSION"
    INSUFFICIENT = "INSUFFICIENT"


@dataclass(frozen=True, slots=True)
class MelodicMeasurement:
    status: MelodicStatus

    note_count: int = 0
    excluded_zero_duration_count: int = 0

    mean_interval: float | None = None
    max_interval: int | None = None

    interval_count: int = 0

    repeated_count: int = 0
    stepwise_count: int = 0
    leap_count: int = 0

    ascending_count: int = 0
    descending_count: int = 0

    overlapping_note_count: int = 0
    onset_group_count: int = 0
    candidate_transition_count: int = 0
    participating_note_count: int = 0
    qualified_run_count: int = 0
    longest_run_notes: int = 0

    @property
    def available(self) -> bool:
        return self.status in (
            MelodicStatus.MEASURED,
            MelodicStatus.PARTIAL,
        )

    @property
    def note_coverage(self) -> float | None:
        if (
            self.status == MelodicStatus.PERCUSSION
            or self.note_count == 0
        ):
            return None

        return (
            self.participating_note_count
            / self.note_count
        )

    @property
    def transition_coverage(self) -> float | None:
        if (
            self.status == MelodicStatus.PERCUSSION
            or self.candidate_transition_count == 0
        ):
            return None

        return (
            self.interval_count
            / self.candidate_transition_count
        )

    @property
    def repeated_fraction(self) -> float | None:
        if not self.available or not self.interval_count:
            return None

        return self.repeated_count / self.interval_count

    @property
    def stepwise_fraction(self) -> float | None:
        if not self.available or not self.interval_count:
            return None

        return self.stepwise_count / self.interval_count

    @property
    def leap_fraction(self) -> float | None:
        if not self.available or not self.interval_count:
            return None

        return self.leap_count / self.interval_count


def measure_melodic_motion(
    notes: np.ndarray,
    *,
    is_percussion: bool = False,
) -> MelodicMeasurement:
    """Measure qualified pitch transitions in one MIDI channel.

    Policies:
        - Input must represent at most one channel.
        - Zero-duration notes are excluded.
        - Notes involved in any overlap are disqualified.
        - Only consecutive onset groups can be connected.
        - Both groups must contain exactly one note.
        - Percussion is not eligible.
        - Rests do not currently terminate qualification.
        - Intervals are measured in chromatic semitones.
    """

    if len(notes) > 0:
        channels = np.unique(notes["channel"])

        if len(channels) > 1:
            raise ValueError(
                "Melodic measurement requires one channel"
            )

        if np.any(notes["start_tick"] < 0):
            raise ValueError("Negative note onset")

        if np.any(notes["duration_ticks"] < 0):
            raise ValueError("Negative note duration")

    positive = notes[notes["duration_ticks"] > 0]

    count = len(positive)
    excluded = len(notes) - count

    percussion = is_percussion or (
        len(notes) > 0
        and int(notes["channel"][0]) == 9
    )

    if percussion:
        return MelodicMeasurement(
            status=MelodicStatus.PERCUSSION,
            note_count=count,
            excluded_zero_duration_count=excluded,
        )

    if count < 2:
        return MelodicMeasurement(
            status=MelodicStatus.INSUFFICIENT,
            note_count=count,
            excluded_zero_duration_count=excluded,
            onset_group_count=count,
        )

    indices = np.argsort(
        positive["start_tick"],
        kind="stable",
    )

    ordered = positive[indices]

    starts = [
        int(note["start_tick"])
        for note in ordered
    ]

    ends = [
        start + int(note["duration_ticks"])
        for start, note in zip(starts, ordered)
    ]

    pitches = [
        int(note["pitch"])
        for note in ordered
    ]

    # A note overlaps an earlier note if its start
    # precedes the largest previously observed end.
    #
    # A note overlaps a later note if its end
    # exceeds the immediately following start.
    #
    # Together these identify every note participating
    # in at least one positive-duration overlap.

    overlapping = [False] * count

    furthest_end = -1

    for i in range(count):
        if starts[i] < furthest_end:
            overlapping[i] = True

        furthest_end = max(
            furthest_end, ends[i]
        )

    for i in range(count - 1):
        if ends[i] > starts[i + 1]:
            overlapping[i] = True

    # Group every positive-duration note by onset.
    # Retain polyphonic groups as transition barriers.

    groups: list[list[int]] = []

    previous_start = None

    for i, start in enumerate(starts):
        if start != previous_start:
            groups.append([])
            previous_start = start

        groups[-1].append(i)

    candidates = len(groups) - 1

    signed: list[int] = []
    participating: set[int] = set()

    runs = 0
    current_run = 0
    longest_run = 0
    previous_edge = -2

    for edge in range(candidates):
        left = groups[edge]
        right = groups[edge + 1]

        if len(left) != 1 or len(right) != 1:
            continue

        a = left[0]
        b = right[0]

        if overlapping[a] or overlapping[b]:
            continue

        signed.append(
            pitches[b] - pitches[a]
        )

        participating.update((a, b))

        if edge == previous_edge + 1:
            current_run += 1

        else:
            runs += 1
            current_run = 2

        longest_run = max(
            longest_run, current_run
        )

        previous_edge = edge

    interval_count = len(signed)
    overlap_count = sum(overlapping)
    participating_count = len(participating)

    common = {
        "note_count": count,
        "excluded_zero_duration_count": excluded,
        "overlapping_note_count": overlap_count,
        "onset_group_count": len(groups),
        "candidate_transition_count": candidates,
        "participating_note_count": participating_count,
        "qualified_run_count": runs,
        "longest_run_notes": longest_run,
    }

    if interval_count == 0:
        return MelodicMeasurement(
            status=MelodicStatus.POLYPHONIC,
            **common,
        )

    complete = (
        overlap_count == 0
        and participating_count == count
        and interval_count == candidates
    )

    status = (
        MelodicStatus.MEASURED
        if complete
        else MelodicStatus.PARTIAL
    )

    absolute = [abs(i) for i in signed]

    repeated = sum(i == 0 for i in absolute)
    steps = sum(1 <= i <= 2 for i in absolute)
    leaps = sum(i >= 3 for i in absolute)

    ascending = sum(i > 0 for i in signed)
    descending = sum(i < 0 for i in signed)

    if repeated + steps + leaps != interval_count:
        raise RuntimeError(
            "Interval class conservation failure"
        )

    if ascending + descending + repeated != interval_count:
        raise RuntimeError(
            "Interval direction conservation failure"
        )

    # Each local run contains exactly one more
    # participating note than qualified transition.

    if participating_count != interval_count + runs:
        raise RuntimeError(
            "Local run conservation failure"
        )

    if participating_count > count - overlap_count:
        raise RuntimeError(
            "Overlapping note admitted to melodic measurement"
        )

    return MelodicMeasurement(
        status=status,
        mean_interval=sum(absolute) / interval_count,
        max_interval=max(absolute),
        interval_count=interval_count,
        repeated_count=repeated,
        stepwise_count=steps,
        leap_count=leaps,
        ascending_count=ascending,
        descending_count=descending,
        **common,
    )
