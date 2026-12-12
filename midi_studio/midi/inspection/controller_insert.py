"""Plan explicit-track controller insertion without document or UI I/O."""
from dataclasses import dataclass, replace
import mido
from .controller_edit import EDITABLE_CONTROLLERS, _validate_value
from .controller_initial import _port
from .inventory import inspect_midi, iter_events
from .models import MidiEvent, MidiInventory


@dataclass(frozen=True, slots=True)
class ControllerInsertPlan:
    original_inventory: MidiInventory
    track_index: int
    channel: int
    midi_port: int | None
    controller: int
    value: int
    tick: int
    index: int

    @property
    def label(self):
        return 'Insert ' + EDITABLE_CONTROLLERS[self.controller] + ' Event'


def plan_controller_insert(midi, *, track_index, channel, midi_port, controller, value, tick):
    _validate_value(value)
    if type(controller) is not int or controller not in EDITABLE_CONTROLLERS:
        raise ValueError('Unsupported controller')
    if type(channel) is not int or not 0 <= channel <= 15:
        raise ValueError('Invalid channel')
    if midi_port is not None and (type(midi_port) is not int or not 0 <= midi_port <= 255):
        raise ValueError('Invalid port')
    if midi.type not in (0, 1) or midi.ticks_per_beat <= 0:
        raise ValueError('Requires synchronous PPQN MIDI')
    inv = inspect_midi(midi)
    if type(track_index) is not int or not 0 <= track_index < len(inv.tracks):
        raise ValueError('Invalid track')
    track = inv.tracks[track_index]
    if type(tick) is not int or not 0 <= tick <= track.end_tick:
        raise ValueError('Tick outside selected track')
    route = [e for e in iter_events(inv) if e.channel == channel and _port(e.midi_port) == _port(midi_port)]
    if not any(e.track_index == track_index for e in route):
        raise ValueError('Selected track does not carry this route')
    # No silent duplicate or replacement, including on another track.
    at_tick = [e for e in route if e.absolute_tick == tick]
    if any(e.message_type == 'control_change' and e.value('control') == controller for e in at_tick):
        raise ValueError('Controller already declared at this tick; edit existing event')
    setup = [e.identity for e in at_tick if e.message_type == 'program_change' or
             (e.message_type == 'control_change' and e.value('control') in (0, 32, 121))]
    notes = [e.identity for e in at_tick if e.message_type == 'note_on' and e.value('velocity', 0) > 0]
    events = track.events
    port = None
    candidates = []
    for i in range(len(events) + 1):
        previous_tick = events[i-1].absolute_tick if i else 0
        next_tick = events[i].absolute_tick if i < len(events) else track.end_tick
        key = (track_index, i)
        if (previous_tick <= tick <= next_tick and _port(port) == _port(midi_port)
                and all(k < key for k in setup) and all(key <= k for k in notes)):
            candidates.append((i, port))
        if i == len(events) or events[i].message_type == 'end_of_track':
            break
        if events[i].message_type == 'midi_port':
            port = events[i].value('port')
    if not candidates:
        raise ValueError('No safe insertion point on selected route')
    i, port = candidates[-1]
    return ControllerInsertPlan(inv, track_index, channel, port, controller, value, tick, i)


def apply_controller_insert(midi, plan):
    if not isinstance(plan, ControllerInsertPlan):
        raise TypeError('Expected ControllerInsertPlan')
    if inspect_midi(midi) != plan.original_inventory:
        raise RuntimeError('Obsolete controller insertion plan')
    fresh = plan_controller_insert(midi, track_index=plan.track_index, channel=plan.channel,
                                   midi_port=plan.midi_port, controller=plan.controller,
                                   value=plan.value, tick=plan.tick)
    if fresh != plan:
        raise RuntimeError('Invalid controller insertion plan')
    inv = plan.original_inventory
    ti, i = plan.track_index, plan.index
    old = inv.tracks[ti]
    delta = plan.tick - (old.events[i-1].absolute_tick if i else 0)
    event = MidiEvent(ti, i, plan.tick, delta, 'control_change', plan.channel,
                      plan.midi_port, False, (('control', plan.controller), ('value', plan.value)))
    suffix = tuple(replace(e, event_index=e.event_index+1,
                           delta_ticks=e.delta_ticks-delta if j == 0 else e.delta_ticks)
                   for j, e in enumerate(old.events[i:]))
    tracks = list(inv.tracks)
    tracks[ti] = replace(old, events=old.events[:i]+(event,)+suffix)
    expected = replace(inv, tracks=tuple(tracks))
    track = midi.tracks[ti]
    backup = track[:]
    try:
        if i < len(track):
            track[i] = track[i].copy(time=track[i].time-delta)
        track.insert(i, mido.Message('control_change', channel=plan.channel,
                                     control=plan.controller, value=plan.value, time=delta))
        if inspect_midi(midi) != expected:
            raise RuntimeError('Insertion changed unrelated MIDI evidence')
    except BaseException:
        track[:] = backup
        raise
    return True
