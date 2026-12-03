"""Deterministic symbolic note activity measurements.

Measurements describe admitted MIDI note intervals, not
independent musical voices or sounding synthesizer voices.

All durations are measured in MIDI ticks.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class NoteActivity:
    note_count: int = 0
    positive_duration_count: int = 0
    zero_duration_count: int = 0

    peak_polyphony: int = 0
    mean_polyphony: float = 0.0

    active_ticks: int = 0
    polyphonic_ticks: int = 0
    note_ticks: int = 0

    onset_group_count: int = 0
    simultaneous_onset_count: int = 0

    @property
    def polyphonic_fraction(self) -> float:
        if self.active_ticks == 0:
            return 0.0

        return self.polyphonic_ticks / self.active_ticks

    @property
    def is_monophonic(self) -> bool:
        """No positive-duration note overlap.

        An empty passage is not classified as monophonic.
        """
        return (
            self.positive_duration_count > 0
            and self.peak_polyphony == 1
        )


def measure_note_activity(
    notes: np.ndarray,
) -> NoteActivity:
    """Measure simultaneous activity in admitted note records.

    The input may contain one channel, several channels,
    or an entire document.

    Note intervals are half-open: [start, end).
    Zero-duration notes contribute only to onset statistics.
    """

    if len(notes) == 0:
        return NoteActivity()

    events: Counter[int] = Counter()
    onsets: Counter[int] = Counter()

    positive_count = 0
    zero_count = 0
    note_ticks = 0

    for note in notes:
        start = int(note["start_tick"])
        duration = int(note["duration_ticks"])

        if start < 0:
            raise ValueError("Negative note onset")

        if duration < 0:
            raise ValueError("Negative note duration")

        onsets[start] += 1

        if duration == 0:
            zero_count += 1
            continue

        positive_count += 1
        note_ticks += duration

        end = start + duration

        events[start] += 1
        events[end] -= 1

    active = 0
    peak = 0

    active_ticks = 0
    polyphonic_ticks = 0
    integrated_activity = 0

    previous = min(events) if events else 0

    for tick in sorted(events):
        elapsed = tick - previous

        if elapsed > 0:
            if active > 0:
                active_ticks += elapsed
                integrated_activity += active * elapsed

            if active >= 2:
                polyphonic_ticks += elapsed

        # Apply all starts and endings at this position
        # together. Adjacent notes do not overlap.
        active += events[tick]

        if active < 0:
            raise RuntimeError(
                "Invalid note activity balance"
            )

        peak = max(peak, active)
        previous = tick

    if active != 0:
        raise RuntimeError(
            "Unbalanced note activity events"
        )

    # Integral of concurrent activity must equal the
    # sum of all positive note durations.
    if integrated_activity != note_ticks:
        raise RuntimeError(
            "Note activity conservation failure"
        )

    mean = (
        integrated_activity / active_ticks
        if active_ticks > 0
        else 0.0
    )

    return NoteActivity(
        note_count=len(notes),
        positive_duration_count=positive_count,
        zero_duration_count=zero_count,
        peak_polyphony=peak,
        mean_polyphony=mean,
        active_ticks=active_ticks,
        polyphonic_ticks=polyphonic_ticks,
        note_ticks=note_ticks,
        onset_group_count=len(onsets),
        simultaneous_onset_count=sum(
            count > 1 for count in onsets.values()
        ),
    )


def measure_channel_activity(
    notes: np.ndarray,
) -> dict[int, NoteActivity]:
    """Measure symbolic note activity independently per channel."""

    if len(notes) == 0:
        return {}

    return {
        int(channel): measure_note_activity(
            notes[notes["channel"] == channel]
        )
        for channel in np.unique(notes["channel"])
    }
