"""Exact controller deletion, preserving all surviving event times."""
from dataclasses import dataclass, replace
from .controller_edit import EDITABLE_CONTROLLERS, _validate_target
from .inventory import inspect_midi, event_at
from .models import MidiEvent, MidiInventory


@dataclass(frozen=True, slots=True)
class ControllerDeletePlan:
    original_inventory: MidiInventory
    target: MidiEvent

    @property
    def label(self):
        return 'Delete ' + EDITABLE_CONTROLLERS[self.target.value('control')] + ' Event'


def plan_controller_delete(midi, target):
    _validate_target(target)
    if midi.type not in (0, 1) or midi.ticks_per_beat <= 0:
        raise ValueError('Requires synchronous PPQN MIDI')
    inv = inspect_midi(midi)
    if event_at(inv, target.identity) != target:
        raise RuntimeError('Selected controller event has changed')
    track = inv.tracks[target.track_index]
    if target.event_index + 1 == len(track.events) and target.delta_ticks:
        raise ValueError('Cannot preserve duration without a following event')
    return ControllerDeletePlan(inv, target)


def expected_controller_delete_inventory(plan):
    inv, target = plan.original_inventory, plan.target
    ti, i = target.identity
    old = inv.tracks[ti]
    suffix = tuple(replace(e, event_index=e.event_index - 1,
                           delta_ticks=e.delta_ticks + (target.delta_ticks if j == 0 else 0))
                   for j, e in enumerate(old.events[i+1:]))
    tracks = list(inv.tracks)
    tracks[ti] = replace(old, events=old.events[:i] + suffix)
    return replace(inv, tracks=tuple(tracks))


def apply_controller_delete(midi, plan):
    if not isinstance(plan, ControllerDeletePlan):
        raise TypeError('Expected ControllerDeletePlan')
    if inspect_midi(midi) != plan.original_inventory:
        raise RuntimeError('Obsolete controller deletion plan')
    if plan_controller_delete(midi, plan.target) != plan:
        raise RuntimeError('Invalid controller deletion plan')
    expected = expected_controller_delete_inventory(plan)
    ti, i = plan.target.identity
    track = midi.tracks[ti]
    backup = track[:]
    try:
        if i + 1 < len(track):
            track[i+1] = track[i+1].copy(time=track[i+1].time + track[i].time)
        del track[i]
        if inspect_midi(midi) != expected:
            raise RuntimeError('Deletion changed unrelated MIDI evidence')
    except BaseException:
        track[:] = backup
        raise
    return True
