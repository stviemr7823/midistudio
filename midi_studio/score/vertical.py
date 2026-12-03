"""Exact sounding-note collections from MIDI source evidence."""

from __future__ import annotations

from dataclasses import dataclass
from collections import defaultdict

import numpy as np

from midi_studio.midi.measure_map import MeasureMap


@dataclass(frozen=True, slots=True)
class VerticalObservation:
    """A constant sounding-note membership over [start, end).

    Note indices refer to rows of the original note array.
    Pitch collections retain doublings. No harmonic
    interpretation is implied.
    """

    start_tick: int
    end_tick: int
    note_indices: tuple[int, ...]
    pitches: tuple[int, ...]
    pitch_classes: tuple[int, ...]
    bass_pitch: int | None
    bar_1: int

    @property
    def duration_ticks(self) -> int:
        return self.end_tick - self.start_tick

    @property
    def is_silent(self) -> bool:
        return not self.note_indices


def reconstruct_verticals(
    notes: np.ndarray,
    measure_map: MeasureMap,
    *,
    include_percussion: bool = False,
) -> tuple[VerticalObservation, ...]:
    """Reconstruct exact vertical note membership.

    Zero-duration notes contribute no sounding interval.
    Simultaneous endings and beginnings are resolved at
    the same boundary. Silence is retained from tick zero
    through the authoritative score endpoint.

    This observes extracted note lifetimes, not acoustic
    sustain, release envelopes or pitch-bend trajectories.
    """

    total_ticks = int(measure_map.total_ticks)

    if total_ticks < 0:
        raise ValueError("Negative score duration")

    starts: dict[int, list[int]] = defaultdict(list)
    ends: dict[int, list[int]] = defaultdict(list)
    pitches: dict[int, int] = {}

    for index, row in enumerate(notes):

        channel = int(row["channel"])
        pitch = int(row["pitch"])
        start = int(row["start_tick"])
        duration = int(row["duration_ticks"])

        if channel == 9 and not include_percussion:
            continue

        if duration == 0:
            continue

        if duration < 0 or start < 0:
            raise ValueError("Invalid note lifetime")

        if not 0 <= pitch <= 127:
            raise ValueError("Invalid MIDI pitch")

        end = start + duration

        if end > total_ticks:
            raise ValueError(
                "Note extends beyond MeasureMap endpoint"
            )

        starts[start].append(index)
        ends[end].append(index)
        pitches[index] = pitch

    if total_ticks == 0:
        return ()

    boundaries = sorted(
        {0, total_ticks}
        | starts.keys()
        | ends.keys()
    )

    active: set[int] = set()
    observations: list[VerticalObservation] = []

    for left, right in zip(
        boundaries, boundaries[1:]
    ):

        # Half-open interval semantics:
        # notes ending here are no longer sounding.

        active.difference_update(
            ends.get(left, ())
        )

        active.update(
            starts.get(left, ())
        )

        if right <= left:
            continue

        indices = tuple(sorted(active))

        sounding = tuple(sorted(
            pitches[i] for i in indices
        ))

        classes = tuple(sorted({
            pitch % 12
            for pitch in sounding
        }))

        observations.append(VerticalObservation(
            start_tick=left,
            end_tick=right,
            note_indices=indices,
            pitches=sounding,
            pitch_classes=classes,
            bass_pitch=sounding[0] if sounding else None,
            bar_1=measure_map.tick_to_bar(left) + 1,
        ))

    return tuple(observations)
