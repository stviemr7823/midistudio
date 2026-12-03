"""Deterministic relationships between vertical observations.

Collection runs consolidate identical descriptive evidence.
Recurrences preserve relationships between different
collections without declaring harmonic equivalence.

No source notes or vertical observations are modified.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import Iterable

import numpy as np

from midi_studio.score.vertical import VerticalObservation


class TransitionKind(StrEnum):

    SAME_COLLECTION = "same_collection"
    ADDITION = "addition"
    REMOVAL = "removal"
    PARTIAL_REPLACEMENT = "partial_replacement"
    DISJOINT = "disjoint"
    FROM_SILENCE = "from_silence"
    TO_SILENCE = "to_silence"
    BOTH_SILENT = "both_silent"


class RecurrenceKind(StrEnum):

    REMOVAL_ONLY = "removal_only"
    ADDITION_ONLY = "addition_only"
    REPLACEMENT = "replacement"
    BASS_ONLY = "bass_only"
    SILENCE = "silence"


@dataclass(frozen=True, slots=True)
class CollectionRun:

    first_index: int
    last_index: int

    start_tick: int
    end_tick: int

    pitch_classes: tuple[int, ...]
    bass_class: int | None

    @property
    def duration_ticks(self) -> int:
        return self.end_tick - self.start_tick

    @property
    def observation_count(self) -> int:
        return self.last_index - self.first_index + 1

    @property
    def identity(self):
        return self.pitch_classes, self.bass_class


@dataclass(frozen=True, slots=True)
class CollectionTransition:

    left_index: int
    right_index: int

    boundary_tick: int

    kind: TransitionKind

    shared_pitch_classes: tuple[int, ...]
    added_pitch_classes: tuple[int, ...]
    removed_pitch_classes: tuple[int, ...]

    persistent_note_indices: tuple[int, ...]

    bass_class_unchanged: bool
    bass_pitch_unchanged: bool
    exact_pitches_unchanged: bool

    @property
    def pitch_class_similarity(self) -> Fraction | None:

        union_size = (
            len(self.shared_pitch_classes)
            + len(self.added_pitch_classes)
            + len(self.removed_pitch_classes)
        )

        if union_size == 0:
            return None

        return Fraction(
            len(self.shared_pitch_classes),
            union_size,
        )


@dataclass(frozen=True, slots=True)
class ArticulationMatch:

    left_note_index: int
    right_note_index: int

    channel: int
    pitch: int

    gap_ticks: int

    left_duration_ticks: int
    right_duration_ticks: int

    @property
    def pitch_class(self) -> int:
        return self.pitch % 12

    @property
    def relative_gap(self) -> Fraction:

        return Fraction(
            self.gap_ticks,
            min(
                self.left_duration_ticks,
                self.right_duration_ticks,
            ),
        )


@dataclass(frozen=True, slots=True)
class TransientAddition:

    note_index: int
    channel: int
    pitch: int
    start_tick: int
    end_tick: int

    @property
    def pitch_class(self) -> int:
        return self.pitch % 12

    @property
    def duration_ticks(self) -> int:
        return self.end_tick - self.start_tick


@dataclass(frozen=True, slots=True)
class CollectionRecurrence:

    left_run_index: int
    middle_run_index: int
    right_run_index: int

    kind: RecurrenceKind

    added_pitch_classes: tuple[int, ...]
    removed_pitch_classes: tuple[int, ...]

    persistent_note_indices: tuple[int, ...]

    bass_class_unchanged: bool

    articulation_matches: tuple[ArticulationMatch, ...]
    transient_additions: tuple[TransientAddition, ...]

    @property
    def all_removed_classes_matched(self) -> bool:

        return (
            bool(self.removed_pitch_classes)
            and set(self.removed_pitch_classes) == {
                m.pitch_class
                for m in self.articulation_matches
            }
        )

    @property
    def all_added_classes_accounted_for(self) -> bool:

        return (
            bool(self.added_pitch_classes)
            and set(self.added_pitch_classes) == {
                n.pitch_class
                for n in self.transient_additions
            }
        )


@dataclass(frozen=True, slots=True)
class ContinuityAnalysis:

    verticals: tuple[VerticalObservation, ...]

    runs: tuple[CollectionRun, ...]

    transitions: tuple[CollectionTransition, ...]

    recurrences: tuple[CollectionRecurrence, ...]


def _bass_class(v: VerticalObservation) -> int | None:

    if v.bass_pitch is None:
        return None

    return v.bass_pitch % 12


def _identity(v: VerticalObservation):

    return v.pitch_classes, _bass_class(v)


def _validate_chronology(verticals):

    for v in verticals:

        if v.end_tick <= v.start_tick:
            raise ValueError(
                "Non-positive vertical duration"
            )

    for left, right in zip(verticals, verticals[1:]):

        if left.end_tick != right.start_tick:
            raise ValueError(
                "Vertical chronology must be contiguous"
            )


def build_collection_runs(
    verticals: Iterable[VerticalObservation],
) -> tuple[CollectionRun, ...]:

    verticals = tuple(verticals)

    _validate_chronology(verticals)

    if not verticals:
        return ()

    runs = []
    first = 0

    def append_run(left, right):

        a = verticals[left]
        b = verticals[right]

        runs.append(CollectionRun(
            first_index=left,
            last_index=right,
            start_tick=a.start_tick,
            end_tick=b.end_tick,
            pitch_classes=a.pitch_classes,
            bass_class=_bass_class(a),
        ))

    for index in range(1, len(verticals)):

        if _identity(verticals[index]) != _identity(
            verticals[first]
        ):

            append_run(first, index - 1)
            first = index

    append_run(first, len(verticals) - 1)

    return tuple(runs)


def describe_transition(
    left: VerticalObservation,
    right: VerticalObservation,
    *,
    left_index: int,
) -> CollectionTransition:

    if left.end_tick != right.start_tick:
        raise ValueError(
            "Transition requires contiguous observations"
        )

    a = set(left.pitch_classes)
    b = set(right.pitch_classes)

    if not a and not b:
        kind = TransitionKind.BOTH_SILENT

    elif not a:
        kind = TransitionKind.FROM_SILENCE

    elif not b:
        kind = TransitionKind.TO_SILENCE

    elif a == b:
        kind = TransitionKind.SAME_COLLECTION

    elif a < b:
        kind = TransitionKind.ADDITION

    elif b < a:
        kind = TransitionKind.REMOVAL

    elif not a & b:
        kind = TransitionKind.DISJOINT

    else:
        kind = TransitionKind.PARTIAL_REPLACEMENT

    return CollectionTransition(
        left_index=left_index,
        right_index=left_index + 1,
        boundary_tick=right.start_tick,
        kind=kind,
        shared_pitch_classes=tuple(sorted(a & b)),
        added_pitch_classes=tuple(sorted(b - a)),
        removed_pitch_classes=tuple(sorted(a - b)),
        persistent_note_indices=tuple(sorted(
            set(left.note_indices)
            & set(right.note_indices)
        )),
        bass_class_unchanged=(
            bool(a and b)
            and _bass_class(left) == _bass_class(right)
        ),
        bass_pitch_unchanged=(
            bool(a and b)
            and left.bass_pitch == right.bass_pitch
        ),
        exact_pitches_unchanged=(
            left.pitches == right.pitches
        ),
    )


def _note_lifetime(notes, index):

    row = notes[index]

    channel = int(row["channel"])
    pitch = int(row["pitch"])
    start = int(row["start_tick"])
    duration = int(row["duration_ticks"])

    return channel, pitch, start, start + duration


def _articulation_matches(
    notes,
    removed,
    left_ids,
    right_ids,
    start,
    end,
):

    matches = []

    for left_id in sorted(left_ids):

        lc, lp, ls, le = _note_lifetime(
            notes, left_id
        )

        if (
            lp % 12 not in removed
            or le != start
            or le <= ls
        ):
            continue

        for right_id in sorted(right_ids):

            rc, rp, rs, re = _note_lifetime(
                notes, right_id
            )

            if (
                left_id == right_id
                or lc != rc
                or lp != rp
                or rs != end
                or re <= rs
            ):
                continue

            matches.append(ArticulationMatch(
                left_note_index=left_id,
                right_note_index=right_id,
                channel=lc,
                pitch=lp,
                gap_ticks=end - start,
                left_duration_ticks=le - ls,
                right_duration_ticks=re - rs,
            ))

    return tuple(matches)


def _transient_additions(
    notes,
    added,
    middle_ids,
    start,
    end,
):

    result = []

    for index in sorted(middle_ids):

        channel, pitch, onset, ending = (
            _note_lifetime(notes, index)
        )

        if (
            pitch % 12 in added
            and start <= onset < ending <= end
        ):

            result.append(TransientAddition(
                note_index=index,
                channel=channel,
                pitch=pitch,
                start_tick=onset,
                end_tick=ending,
            ))

    return tuple(result)


def _find_recurrences(notes, verticals, runs):

    recurrences = []

    for index in range(1, len(runs) - 1):

        left = runs[index - 1]
        middle = runs[index]
        right = runs[index + 1]

        if (
            not left.pitch_classes
            or left.identity != right.identity
        ):
            continue

        outer = set(left.pitch_classes)
        inner = set(middle.pitch_classes)

        added = inner - outer
        removed = outer - inner

        if not inner:
            kind = RecurrenceKind.SILENCE

        elif removed and not added:
            kind = RecurrenceKind.REMOVAL_ONLY

        elif added and not removed:
            kind = RecurrenceKind.ADDITION_ONLY

        elif removed and added:
            kind = RecurrenceKind.REPLACEMENT

        else:
            kind = RecurrenceKind.BASS_ONLY

        left_ids = set(
            verticals[left.last_index].note_indices
        )

        right_ids = set(
            verticals[right.first_index].note_indices
        )

        persistent = left_ids & right_ids
        middle_ids = set()

        for v in verticals[
            middle.first_index:middle.last_index + 1
        ]:

            ids = set(v.note_indices)

            persistent.intersection_update(ids)
            middle_ids.update(ids)

        matches = _articulation_matches(
            notes,
            removed,
            left_ids,
            right_ids,
            middle.start_tick,
            middle.end_tick,
        )

        additions = _transient_additions(
            notes,
            added,
            middle_ids,
            middle.start_tick,
            middle.end_tick,
        )

        recurrences.append(CollectionRecurrence(
            left_run_index=index - 1,
            middle_run_index=index,
            right_run_index=index + 1,
            kind=kind,
            added_pitch_classes=tuple(sorted(added)),
            removed_pitch_classes=tuple(sorted(removed)),
            persistent_note_indices=tuple(sorted(
                persistent
            )),
            bass_class_unchanged=(
                left.bass_class == middle.bass_class
            ),
            articulation_matches=matches,
            transient_additions=additions,
        ))

    return tuple(recurrences)


def analyze_continuity(
    notes: np.ndarray,
    verticals: Iterable[VerticalObservation],
) -> ContinuityAnalysis:
    """Recover descriptive collection relationships.

    Vertical note indices must refer to the supplied
    original note array.

    Matching pitch and channel does not establish
    independent voice or track identity.
    """

    verticals = tuple(verticals)

    runs = build_collection_runs(verticals)

    for v in verticals:

        for index in v.note_indices:

            if not 0 <= index < len(notes):
                raise ValueError(
                    "Invalid vertical note reference"
                )

    transitions = tuple(
        describe_transition(
            left,
            right,
            left_index=index,
        )
        for index, (left, right) in enumerate(
            zip(verticals, verticals[1:])
        )
    )

    recurrences = _find_recurrences(
        notes, verticals, runs
    )

    return ContinuityAnalysis(
        verticals=verticals,
        runs=runs,
        transitions=transitions,
        recurrences=recurrences,
    )
