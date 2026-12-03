"""Chronological musical sequences for structural comparison.

Sequence extraction is descriptive. MIDI channels are not
assumed to identify independent musical voices.

No repetition search, rhythmic quantization, harmonic
interpretation or approximate matching is performed here.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import Iterable

import numpy as np

from midi_studio.score.vertical import VerticalObservation

from midi_studio.score.continuity import (
    CollectionRun,
    ContinuityAnalysis,
)


Tick = int | Fraction


class SequenceKind(StrEnum):

    MONOPHONIC = "monophonic"
    VERTICAL = "vertical"
    COLLECTION_RUN = "collection_run"


@dataclass(frozen=True, slots=True)
class SequenceEvent:

    start_tick: Tick
    end_tick: Tick

    source_index: int

    pitch: int | None = None
    pitch_classes: tuple[int, ...] = ()
    bass_class: int | None = None

    @property
    def duration_ticks(self) -> Tick:

        return self.end_tick - self.start_tick


@dataclass(frozen=True, slots=True)
class MusicalSequence:

    identity: str
    kind: SequenceKind
    channel: int | None

    events: tuple[SequenceEvent, ...]

    @property
    def event_count(self) -> int:

        return len(self.events)

    @property
    def start_tick(self) -> Tick | None:

        return (
            self.events[0].start_tick
            if self.events else None
        )

    @property
    def end_tick(self) -> Tick | None:

        return (
            self.events[-1].end_tick
            if self.events else None
        )


@dataclass(frozen=True, slots=True)
class ChannelInventory:

    channel: int

    notes: int
    retained_monophonic_notes: int
    excluded_overlapping_notes: int

    portions: int
    longest_portion: int


@dataclass(frozen=True, slots=True)
class MonophonicExtraction:

    sequences: tuple[MusicalSequence, ...]

    channels: tuple[ChannelInventory, ...]

    source_note_count: int

    excluded_percussion_indices: tuple[int, ...]
    excluded_zero_duration_indices: tuple[int, ...]
    excluded_overlapping_indices: tuple[int, ...]

    @property
    def retained_note_count(self) -> int:

        return sum(
            s.event_count for s in self.sequences
        )


@dataclass(frozen=True, slots=True)
class SequenceAnalysis:

    monophonic: MonophonicExtraction

    vertical: MusicalSequence

    collection_runs: MusicalSequence

    @property
    def sequences(self) -> tuple[MusicalSequence, ...]:

        return (
            *self.monophonic.sequences,
            self.vertical,
            self.collection_runs,
        )


def _exact_tick(value) -> Tick:
    """Preserve exact integer and fractional chronology."""

    if isinstance(value, Fraction):

        return value

    if isinstance(value, (int, np.integer)):

        return int(value)

    raise TypeError(
        "Sequence chronology requires exact ticks"
    )


def extract_monophonic_sequences(
    notes: np.ndarray,
    *,
    include_percussion: bool = False,
) -> MonophonicExtraction:
    """Extract unambiguous monophonic channel portions.

    Connected groups of overlapping notes are excluded.

    An excluded overlapping group separates the surrounding
    monophonic portions. Touching note lifetimes do not
    overlap.

    Rests do not independently terminate portions.

    Original note indices are retained, including indices
    of excluded notes.
    """

    channels = defaultdict(list)

    percussion = []
    zero_duration = []
    overlapping = []

    for i, row in enumerate(notes):

        channel = int(row["channel"])
        pitch = int(row["pitch"])

        start = _exact_tick(row["start_tick"])
        duration = _exact_tick(row["duration_ticks"])

        if not 0 <= channel <= 15:

            raise ValueError("Invalid MIDI channel")

        if not 0 <= pitch <= 127:

            raise ValueError("Invalid MIDI pitch")

        if start < 0 or duration < 0:

            raise ValueError("Invalid note lifetime")

        if channel == 9 and not include_percussion:

            percussion.append(i)
            continue

        if duration == 0:

            zero_duration.append(i)
            continue

        channels[channel].append(
            SequenceEvent(
                start_tick=start,
                end_tick=start + duration,
                source_index=i,
                pitch=pitch,
            )
        )

    portions = []
    inventory = []

    for channel, events in sorted(channels.items()):

        events.sort(
            key=lambda e: (
                e.start_tick,
                e.end_tick,
                e.source_index,
            )
        )

        group = []
        group_end = None

        current = []
        channel_portions = []

        excluded_count = 0

        def flush_portion():

            if not current:

                return

            channel_portions.append(
                MusicalSequence(
                    identity=(
                        f"channel-{channel}"
                        f"-portion-{len(channel_portions)}"
                    ),
                    kind=SequenceKind.MONOPHONIC,
                    channel=channel,
                    events=tuple(current),
                )
            )

            current.clear()

        def consume_group():

            nonlocal excluded_count

            if len(group) == 1:

                current.append(group[0])

            elif group:

                flush_portion()

                excluded_count += len(group)

                overlapping.extend(
                    e.source_index for e in group
                )

            group.clear()

        for event in events:

            if (
                group
                and event.start_tick >= group_end
            ):

                consume_group()
                group_end = None

            group.append(event)

            group_end = (
                event.end_tick
                if group_end is None
                else max(group_end, event.end_tick)
            )

        consume_group()
        flush_portion()

        retained = sum(
            s.event_count for s in channel_portions
        )

        if retained + excluded_count != len(events):

            raise RuntimeError(
                "Channel note accounting failure"
            )

        inventory.append(
            ChannelInventory(
                channel=channel,
                notes=len(events),

                retained_monophonic_notes=retained,

                excluded_overlapping_notes=excluded_count,

                portions=len(channel_portions),

                longest_portion=max(
                    (
                        s.event_count
                        for s in channel_portions
                    ),
                    default=0,
                ),
            )
        )

        portions.extend(channel_portions)

    result = MonophonicExtraction(
        sequences=tuple(portions),
        channels=tuple(inventory),

        source_note_count=len(notes),

        excluded_percussion_indices=tuple(
            sorted(percussion)
        ),

        excluded_zero_duration_indices=tuple(
            sorted(zero_duration)
        ),

        excluded_overlapping_indices=tuple(
            sorted(overlapping)
        ),
    )

    accounted = (
        result.retained_note_count
        + len(percussion)
        + len(zero_duration)
        + len(overlapping)
    )

    if accounted != len(notes):

        raise RuntimeError(
            "Source note accounting failure"
        )

    return result


def _check_contiguous(
    events: tuple[SequenceEvent, ...],
) -> None:

    previous_end = None

    for event in events:

        if (
            event.start_tick < 0
            or event.end_tick <= event.start_tick
        ):

            raise ValueError(
                "Invalid chronological event"
            )

        if (
            previous_end is not None
            and event.start_tick != previous_end
        ):

            raise ValueError(
                "Noncontiguous chronological evidence"
            )

        previous_end = event.end_tick


def extract_vertical_sequence(
    verticals: Iterable[VerticalObservation],
) -> MusicalSequence:
    """Preserve vertical chronology, silence and bass pitch."""

    events = tuple(
        SequenceEvent(
            start_tick=_exact_tick(v.start_tick),
            end_tick=_exact_tick(v.end_tick),

            source_index=i,

            pitch=v.bass_pitch,

            pitch_classes=tuple(v.pitch_classes),

            bass_class=(
                v.bass_pitch % 12
                if v.bass_pitch is not None
                else None
            ),
        )
        for i, v in enumerate(verticals)
    )

    _check_contiguous(events)

    return MusicalSequence(
        identity="verticals",
        kind=SequenceKind.VERTICAL,
        channel=None,
        events=events,
    )


def extract_collection_sequence(
    runs: Iterable[CollectionRun],
) -> MusicalSequence:
    """Preserve the existing MS20 collection runs.

    Run indices refer to the supplied continuity analysis.

    A bass class is retained without inventing an absolute
    bass pitch for the entire run.
    """

    events = tuple(
        SequenceEvent(
            start_tick=_exact_tick(r.start_tick),
            end_tick=_exact_tick(r.end_tick),

            source_index=i,

            pitch_classes=tuple(r.pitch_classes),

            bass_class=r.bass_class,
        )
        for i, r in enumerate(runs)
    )

    _check_contiguous(events)

    return MusicalSequence(
        identity="collection-runs",
        kind=SequenceKind.COLLECTION_RUN,
        channel=None,
        events=events,
    )


def extract_sequences(
    notes: np.ndarray,
    continuity: ContinuityAnalysis,
    *,
    include_percussion: bool = False,
) -> SequenceAnalysis:
    """Prepare existing evidence for sequence comparison.

    Vertical and run chronology is taken directly from
    the supplied continuity analysis.

    The caller must supply the source notes from which
    that analysis was derived. Its percussion policy
    must agree with the requested melodic policy.
    """

    return SequenceAnalysis(
        monophonic=extract_monophonic_sequences(
            notes,
            include_percussion=include_percussion,
        ),

        vertical=extract_vertical_sequence(
            continuity.verticals
        ),

        collection_runs=extract_collection_sequence(
            continuity.runs
        ),
    )
