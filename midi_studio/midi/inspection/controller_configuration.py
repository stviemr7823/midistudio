"""Atomic initial effect configuration for a private working MIDI document."""
from dataclasses import dataclass

import mido

from .controller_initial import plan_initial_controller, apply_initial_controller
from .inventory import inspect_midi
from ..working_copy import WorkingMidi


@dataclass(frozen=True, slots=True)
class InitialEffects:
    reverb: int | None
    chorus: int | None


def read_initial_effects(document: WorkingMidi, *, track_index, channel, midi_port):
    """Return safe editable declarations; None means absent, not effective zero.

    Ambiguous or unsupported initialization raises rather than guessing.
    """
    midi = mido.MidiFile(str(document.working_path))
    route = dict(track_index=track_index, channel=channel, midi_port=midi_port)
    values = []
    for cc in (91, 93):
        plan = plan_initial_controller(midi, **route, controller=cc, value=0)
        values.append(None if plan.operation == 'insert' else
                      plan.original_inventory.tracks[plan.track_index].events[plan.index].value('value'))
    return InitialEffects(*values)


def configure_initial_effects(document: WorkingMidi, *, track_index, channel,
                              midi_port, reverb=None, chorus=None,
                              validate=None) -> bool:
    """Apply requested sends in one transaction. None leaves a send untouched.

    The owner must serialize calls, as required by WorkingMidi. The optional
    candidate validator runs before commit. No-op requests do not rewrite MIDI.
    """
    route = dict(track_index=track_index, channel=channel, midi_port=midi_port)
    requested = [(cc, value) for cc, value in ((91, reverb), (93, chorus))
                 if value is not None]
    before = document.fingerprint  # also checks document is open
    candidate = mido.MidiFile(str(document.working_path))
    original = inspect_midi(candidate)
    changed = False
    # Preflight the full operation on a private in-memory candidate.
    for cc, value in requested:
        plan = plan_initial_controller(candidate, **route, controller=cc, value=value)
        changed = apply_initial_controller(candidate, plan) or changed
    if not changed:
        return False
    expected = inspect_midi(candidate)

    def transform(midi):
        if document.fingerprint != before or inspect_midi(midi) != original:
            raise RuntimeError('Initial effect configuration is obsolete')
        for cc, value in requested:
            apply_initial_controller(midi, plan_initial_controller(
                midi, **route, controller=cc, value=value))
        if inspect_midi(midi) != expected:
            raise RuntimeError('Initial effect configuration differs from preflight')

    def qualify(path):
        if inspect_midi(mido.MidiFile(str(path))) != expected:
            raise RuntimeError('Initial effect configuration changed during serialization')
        if validate is not None:
            validate(path)

    return document.edit(transform, validate=qualify, label='Initial Reverb / Chorus')
