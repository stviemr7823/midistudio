"""Exact program declaration editing; preserves bank and all other messages."""

from __future__ import annotations

from dataclasses import dataclass, replace

import mido

from .inventory import inspect_midi
from .models import MidiEvent, MidiInventory


@dataclass(frozen=True, slots=True)
class ProgramEditPlan:

    original_inventory: MidiInventory

    target: MidiEvent

    new_value: int

    @property
    def old_value(self):
        return self.target.value("program")

    @property
    def changed(self):
        return self.old_value != self.new_value

    @property
    def label(self):
        return "Edit Program Event"


def _validate_value(value):

    # Reject booleans, fractional values, strings
    # and implicit conversions.

    if type(value) is not int:

        raise ValueError(
            "Program value must be an integer"
        )

    if not 0 <= value <= 127:

        raise ValueError(
            "Program value must be between 0 and 127"
        )


def _validate_target(target):

    if not isinstance(target, MidiEvent):

        raise TypeError(
            "Expected an inspected MIDI event"
        )

    if target.message_type != "program_change":
        raise ValueError("Selected event is not a program declaration")


def _event_at(inventory, identity):

    track, index = identity

    if (
        not 0 <= track < len(inventory.tracks)
        or not 0 <= index
            < len(inventory.tracks[track].events)
    ):

        raise RuntimeError(
            "Selected MIDI event no longer exists"
        )

    return inventory.tracks[track].events[index]


def plan_program_edit(
    midi: mido.MidiFile,
    target: MidiEvent,
    value: int,
) -> ProgramEditPlan:

    _validate_value(value)
    _validate_target(target)

    if midi.type not in (0, 1):

        raise ValueError(
            "Program editing requires MIDI format 0 or 1"
        )

    if midi.ticks_per_beat <= 0:

        raise ValueError(
            "Program editing requires PPQN timing"
        )

    inventory = inspect_midi(midi)

    current = _event_at(
        inventory,
        target.identity,
    )

    if current != target:

        raise RuntimeError(
            "Selected program event has changed"
        )

    return ProgramEditPlan(
        original_inventory=inventory,
        target=target,
        new_value=value,
    )


def expected_program_inventory(
    plan: ProgramEditPlan,
) -> MidiInventory:

    """Construct the precise expected post-edit evidence."""

    _validate_value(plan.new_value)
    _validate_target(plan.target)

    inventory = plan.original_inventory

    original = _event_at(
        inventory,
        plan.target.identity,
    )

    if original != plan.target:

        raise RuntimeError(
            "Invalid program edit plan"
        )

    if not plan.changed:
        return inventory

    track_index, event_index = (
        plan.target.identity
    )

    payload = tuple(
        (
            key,
            plan.new_value if key == "program"
            else value,
        )
        for key, value in plan.target.payload
    )

    updated_event = replace(
        plan.target,
        payload=payload,
    )

    tracks = list(inventory.tracks)

    track = tracks[track_index]

    events = list(track.events)

    events[event_index] = updated_event

    tracks[track_index] = replace(
        track,
        events=tuple(events),
    )

    return replace(
        inventory,
        tracks=tuple(tracks),
    )


def apply_program_edit(
    midi: mido.MidiFile,
    plan: ProgramEditPlan,
) -> bool:

    if not isinstance(plan, ProgramEditPlan):

        raise TypeError(
            "Expected a program edit plan"
        )

    expected = expected_program_inventory(
        plan
    )

    current = inspect_midi(midi)

    if current != plan.original_inventory:

        raise RuntimeError(
            "Program edit plan is obsolete"
        )

    if not plan.changed:
        return False

    track_index, event_index = (
        plan.target.identity
    )

    track = midi.tracks[track_index]

    original = track[event_index]

    replacement = original.copy(
        program=plan.new_value
    )

    track[event_index] = replacement

    try:

        actual = inspect_midi(midi)

        if actual != expected:

            raise RuntimeError(
                "Program edit changed unrelated evidence"
            )

    except Exception:

        track[event_index] = original

        raise

    return True
