"""Conservative initial CC91/93 declarations, without document or UI I/O."""
from dataclasses import dataclass, replace

import mido

from .controller_edit import plan_controller_edit, apply_controller_edit, _validate_value
from .inventory import inspect_midi, iter_events
from .models import MidiInventory, MidiEvent


@dataclass(frozen=True, slots=True)
class InitialControllerPlan:
    original_inventory: MidiInventory
    track_index: int
    channel: int
    midi_port: int | None
    controller: int
    value: int
    index: int
    operation: str

    @property
    def changed(self):
        return self.operation != 'noop'


def _port(port):
    # An unspecified SMF port may address the same destination as port zero.
    return 0 if port is None else port


def plan_initial_controller(midi, *, track_index, channel, midi_port, controller, value):
    _validate_value(value)
    if type(controller) is not int or controller not in (91, 93):
        raise ValueError('Only initial Reverb and Chorus are supported')
    if type(channel) is not int or not 0 <= channel <= 15:
        raise ValueError('Invalid channel')
    if midi_port is not None and (type(midi_port) is not int or not 0 <= midi_port <= 255):
        raise ValueError('Invalid MIDI port')
    if midi.type not in (0, 1) or midi.ticks_per_beat <= 0:
        raise ValueError('Requires synchronous PPQN MIDI')
    inv = inspect_midi(midi)
    if type(track_index) is not int or not 0 <= track_index < len(inv.tracks):
        raise ValueError('Invalid track')
    channel_events = [e for e in iter_events(inv) if e.channel == channel]
    route = [e for e in channel_events if _port(e.midi_port) == _port(midi_port)]
    if not route or not any(e.track_index == track_index for e in route):
        raise ValueError('Route missing')
    if len({_port(e.midi_port) for e in channel_events}) != 1:
        raise ValueError('Ambiguous channel across MIDI ports')
    zero_route = [e for e in route if e.absolute_tick == 0]
    programs = [e for e in zero_route if e.message_type == 'program_change']
    if len({e.track_index for e in programs}) > 1:
        raise ValueError('Ambiguous initial program declarations across tracks')
    initial = [e for e in zero_route if e.message_type == 'control_change' and e.value('control') == controller]
    if len(initial) > 1:
        raise ValueError('Ambiguous initial controller declarations')
    # Use the same deterministic same-tick ordering as chronological_events.
    # Refuse setup or sounding notes on the wrong side of the declaration.
    def key(e):
        return (e.track_index, e.event_index)
    notes = [key(e) for e in zero_route if e.message_type == 'note_on' and e.value('velocity', 0) > 0]
    setup = [key(e) for e in zero_route if e.message_type == 'program_change' or
             (e.message_type == 'control_change' and e.value('control') in (0, 32, 121))]
    if initial:
        target = initial[0]
        if any(k <= key(target) for k in notes) or any(k > key(target) for k in setup):
            raise ValueError('Existing declaration conflicts with initial setup or notes')
        track_index, midi_port, index = target.track_index, target.midi_port, target.event_index
        op = 'noop' if target.value('value') == value else 'replace'
    else:
        events = inv.tracks[track_index].events
        zero = [e for e in events if e.absolute_tick == 0]
        limit = next((e.event_index for e in zero if e.message_type == 'end_of_track'), len(zero))
        port = None
        candidates = []
        for i in range(limit + 1):
            k = (track_index, i)
            if (_port(port) == _port(midi_port) and all(j < k for j in setup)
                    and all(k <= j for j in notes)):
                candidates.append((i, port))
            if i < limit and events[i].message_type == 'midi_port':
                port = events[i].value('port')
        if not candidates:
            raise ValueError('No safe tick-zero insertion point for selected port')
        index, midi_port = candidates[-1]
        op = 'insert' 
    return InitialControllerPlan(inv, track_index, channel, midi_port, controller, value, index, op)


def apply_initial_controller(midi, plan):
    if not isinstance(plan, InitialControllerPlan):
        raise TypeError('Expected InitialControllerPlan')
    if inspect_midi(midi) != plan.original_inventory:
        raise RuntimeError('Initial controller plan is obsolete')
    fresh = plan_initial_controller(midi, track_index=plan.track_index, channel=plan.channel,
                                    midi_port=plan.midi_port, controller=plan.controller, value=plan.value)
    if fresh != plan:
        raise RuntimeError('Invalid initial controller plan')
    if plan.operation == 'noop':
        return False
    ti, i = plan.track_index, plan.index
    if plan.operation == 'replace':
        target = plan.original_inventory.tracks[ti].events[i]
        return apply_controller_edit(midi, plan_controller_edit(midi, target, plan.value))
    inv = plan.original_inventory
    tracks = list(inv.tracks)
    old = tracks[ti]
    event = MidiEvent(ti, i, 0, 0, 'control_change', plan.channel, plan.midi_port, False,
                      (('control', plan.controller), ('value', plan.value)))
    expected_events = old.events[:i] + (event,) + tuple(replace(e, event_index=e.event_index + 1) for e in old.events[i:])
    tracks[ti] = replace(old, events=expected_events)
    expected = replace(inv, tracks=tuple(tracks))
    track = midi.tracks[ti]
    track.insert(i, mido.Message('control_change', channel=plan.channel, control=plan.controller, value=plan.value, time=0))
    try:
        if inspect_midi(midi) != expected:
            raise RuntimeError('Insertion changed unrelated MIDI evidence')
    except BaseException:
        del track[i]
        raise
    return True
