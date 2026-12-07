"""Explicit MIDI tempo-event editing.

Unlike passage transformations, point operations
do not automatically restore the preceding tempo.

All unrelated events preserve absolute tick positions.
"""

from dataclasses import dataclass
from math import isfinite

import mido

from midi_studio.midi.tempo_edit import (
    DEFAULT_TEMPO,
    TempoEvent,
    bpm_to_tempo,
    composition_extent,
    tempo_events,
)


@dataclass(frozen=True, slots=True)
class ExplicitTempoPoint:
    track: int
    index: int
    tick: int
    tempo: int

    @property
    def bpm(self):
        return 60000000 / self.tempo


@dataclass(frozen=True, slots=True)
class TempoPointPlan:
    operation: str
    original_points: tuple
    original_extent: int
    ticks_per_beat: int
    midi_type: int
    target: ExplicitTempoPoint | None
    new_tick: int | None
    new_tempo: int | None
    proposed_events: tuple

    @property
    def changed(self):
        if self.operation != "move":
            return True

        return (
            self.target.tick != self.new_tick
            or self.target.tempo != self.new_tempo
        )


def explicit_tempo_points(midi):
    """Return physical tempo events, not implicit defaults."""

    composition_extent(midi)

    points = []

    for track_index, track in enumerate(midi.tracks):
        tick = 0

        for index, message in enumerate(track):
            tick += message.time

            if message.type != "set_tempo":
                continue

            if not 1 <= message.tempo <= 0xFFFFFF:
                raise ValueError("Invalid source tempo")

            points.append(
                ExplicitTempoPoint(
                    track_index,
                    index,
                    tick,
                    message.tempo,
                )
            )

    return tuple(
        sorted(
            points,
            key=lambda point: (
                point.tick,
                point.track,
                point.index,
            ),
        )
    )


def _checked_tick(midi, tick):
    if not isfinite(tick):
        raise ValueError("Invalid tempo position")

    tick = round(tick)

    if not 0 <= tick < composition_extent(midi):
        raise ValueError(
            "Tempo point outside composition"
        )

    return tick


def _checked_target(points, target):
    if not isinstance(target, ExplicitTempoPoint):
        raise TypeError("Expected explicit tempo point")

    if target not in points:
        raise RuntimeError("Tempo point no longer exists")

    if sum(
        point.tick == target.tick
        for point in points
    ) != 1:
        raise ValueError(
            "Ambiguous tempo events at selected tick"
        )


def _effective_map(points):
    effective = {0: DEFAULT_TEMPO}

    for point in sorted(
        points,
        key=lambda p: (
            p.tick,
            p.track,
            p.index,
        ),
    ):
        effective[point.tick] = point.tempo

    return tuple(
        TempoEvent(tick, tempo)
        for tick, tempo in sorted(
            effective.items()
        )
    )


def _build_plan(
    midi,
    operation,
    target=None,
    new_tick=None,
    new_tempo=None,
):
    points = explicit_tempo_points(midi)

    proposed = [
        point
        for point in points
        if point != target
    ]

    if operation in ("insert", "move"):
        proposed.append(
            ExplicitTempoPoint(
                target.track if target else 0,
                target.index if target else -1,
                new_tick,
                new_tempo,
            )
        )

    return TempoPointPlan(
        operation=operation,
        original_points=points,
        original_extent=composition_extent(midi),
        ticks_per_beat=midi.ticks_per_beat,
        midi_type=midi.type,
        target=target,
        new_tick=new_tick,
        new_tempo=new_tempo,
        proposed_events=_effective_map(proposed),
    )


def plan_insert_tempo_point(midi, tick, bpm):
    points = explicit_tempo_points(midi)

    tick = _checked_tick(midi, tick)

    if any(point.tick == tick for point in points):
        raise ValueError(
            "A tempo event already occupies that tick"
        )

    return _build_plan(
        midi,
        "insert",
        new_tick=tick,
        new_tempo=bpm_to_tempo(bpm),
    )


def plan_delete_tempo_point(midi, target):
    points = explicit_tempo_points(midi)

    _checked_target(points, target)

    return _build_plan(
        midi,
        "delete",
        target=target,
    )


def plan_move_tempo_point(
    midi,
    target,
    *,
    tick=None,
    bpm=None,
):
    points = explicit_tempo_points(midi)

    _checked_target(points, target)

    new_tick = (
        target.tick
        if tick is None
        else _checked_tick(midi, tick)
    )

    new_tempo = (
        target.tempo
        if bpm is None
        else bpm_to_tempo(bpm)
    )

    if new_tick != target.tick:
        lower = max(
            (
                point.tick
                for point in points
                if point.tick < target.tick
            ),
            default=-1,
        )

        upper = min(
            (
                point.tick
                for point in points
                if point.tick > target.tick
            ),
            default=composition_extent(midi),
        )

        if not lower < new_tick < upper:
            raise ValueError(
                "Cannot cross a neighboring tempo event"
            )

    return _build_plan(
        midi,
        "move",
        target=target,
        new_tick=new_tick,
        new_tempo=new_tempo,
    )


def _unrelated_events(midi):
    result = []

    for track_index, track in enumerate(midi.tracks):
        tick = 0

        for message in track:
            tick += message.time

            if message.type in (
                "set_tempo",
                "end_of_track",
            ):
                continue

            result.append(
                (
                    track_index,
                    tick,
                    message.copy(time=0),
                )
            )

    return result


def apply_tempo_point_plan(midi, plan):
    """Validate and apply an explicit-event preview.

    The caller's WorkingMidi transaction is responsible
    for complete document revision and ownership checks.
    """

    if not isinstance(plan, TempoPointPlan):
        raise TypeError("Invalid tempo point plan")

    if (
        explicit_tempo_points(midi)
        != plan.original_points
        or composition_extent(midi)
        != plan.original_extent
        or midi.ticks_per_beat
        != plan.ticks_per_beat
        or midi.type != plan.midi_type
    ):
        raise RuntimeError(
            "Tempo point plan no longer matches source"
        )

    # Revalidate public plan fields instead of trusting
    # a caller-constructed dataclass.

    if plan.operation == "insert":
        expected = plan_insert_tempo_point(
            midi,
            plan.new_tick,
            60000000 / plan.new_tempo,
        )

    elif plan.operation == "delete":
        expected = plan_delete_tempo_point(
            midi, plan.target
        )

    elif plan.operation == "move":
        expected = plan_move_tempo_point(
            midi,
            plan.target,
            tick=(
                None
                if plan.new_tick == plan.target.tick
                else plan.new_tick
            ),
            bpm=(
                None
                if plan.new_tempo == plan.target.tempo
                else 60000000 / plan.new_tempo
            ),
        )

    else:
        raise ValueError("Unknown point operation")

    if expected != plan:
        raise ValueError(
            "Inconsistent tempo point plan"
        )

    if not plan.changed:
        return False

    unrelated_before = _unrelated_events(midi)

    candidates = []

    for track_index, track in enumerate(midi.tracks):
        entries = []
        end_markers = []
        tick = 0

        for index, message in enumerate(track):
            tick += message.time

            if message.type == "end_of_track":
                end_markers.append(tick)
                continue

            if (
                plan.target is not None
                and track_index == plan.target.track
                and index == plan.target.index
            ):
                continue

            entries.append(
                (tick, index, message)
            )

        destination = (
            plan.target.track
            if plan.target is not None
            else 0
        )

        if (
            plan.operation in ("insert", "move")
            and track_index == destination
        ):
            entries.append((
                plan.new_tick,
                (
                    plan.target.index
                    if plan.target is not None
                    else -1
                ),
                mido.MetaMessage(
                    "set_tempo",
                    tempo=plan.new_tempo,
                    time=0,
                ),
            ))

        # Preserve the original extent of each track,
        # extending only if a new point requires it.

        original_end = tick

        entries.sort(
            key=lambda entry: (
                entry[0],
                entry[1],
            )
        )

        rebuilt = mido.MidiTrack()

        previous = 0

        for position, _, message in entries:
            rebuilt.append(
                message.copy(
                    time=position - previous
                )
            )

            previous = position

        final_tick = max(
            previous,
            original_end,
            *end_markers,
        )

        rebuilt.append(
            mido.MetaMessage(
                "end_of_track",
                time=final_tick - previous,
            )
        )

        candidates.append(rebuilt)

    verification = mido.MidiFile(
        type=midi.type,
        ticks_per_beat=midi.ticks_per_beat,
        tracks=candidates,
    )

    if (
        tempo_events(verification)
        != plan.proposed_events
    ):
        raise RuntimeError(
            "Proposed tempo map verification failed"
        )

    if (
        _unrelated_events(verification)
        != unrelated_before
    ):
        raise RuntimeError(
            "Unrelated MIDI events changed"
        )

    if (
        composition_extent(verification)
        != plan.original_extent
    ):
        raise RuntimeError(
            "Composition extent changed"
        )

    midi.tracks[:] = candidates

    return True
