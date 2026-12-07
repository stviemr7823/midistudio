"""Deterministic passage dynamics; no Qt or playback dependencies."""
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, isfinite
from io import BytesIO
from copy import deepcopy
import mido
from midi_studio.midi.tempo_edit import composition_extent

CONTROLLERS = {'volume': (7, 100), 'expression': (11, 127)}
MAX_RAMP_POINTS = 256


def _bytes(midi):
    stream = BytesIO()
    midi.save(file=stream)
    return stream.getvalue()


@dataclass(frozen=True)
class DynamicsPlan:
    original: bytes
    proposed: bytes
    parameter: str
    channels: tuple
    start_tick: int
    end_tick: int

    @property
    def changed(self):
        return self.original != self.proposed


def _entries(midi):
    result = []
    for track in midi.tracks:
        tick = 0
        entries = []
        for index, msg in enumerate(track):
            tick += msg.time
            entries.append((tick, index, msg))
        result.append(entries)
    return result


def _value(value, minimum):
    return max(minimum, min(127, round(value)))


def plan_dynamics(midi, parameter, channels, start_tick, end_tick,
                  operation, value, final=None):
    """Scale uses a multiplier; ramp uses absolute endpoint values.

    Controller defaults are GM-oriented fallbacks, not device queries.
    Controller ramps replace existing events in the passage.
    """
    extent = composition_extent(midi)
    if parameter not in ('velocity', *CONTROLLERS):
        raise ValueError('Unknown dynamics parameter')
    channels = tuple(sorted(set(channels)))
    if not channels or any(type(c) is not int or not 0 <= c <= 15 for c in channels):
        raise ValueError('Select valid MIDI channels')
    if not all(isfinite(x) for x in (start_tick, end_tick)):
        raise ValueError('Nonfinite dynamics argument')
    if not 0 <= start_tick < end_tick <= extent:
        raise ValueError('Invalid passage')
    start, end = ceil(Fraction(start_tick)), ceil(Fraction(end_tick))
    if start >= end:
        raise ValueError('Empty tick passage')
    minimum = 1 if parameter == 'velocity' else 0
    if operation not in ('set', 'scale', 'offset', 'ramp', 'contour'):
        raise ValueError('Unknown dynamics operation')
    if operation != 'contour' and not isfinite(value):
        raise ValueError('Nonfinite dynamics value')
    if operation in ('set', 'ramp') and not minimum <= value <= 127:
        raise ValueError('Value outside dynamics range')
    if operation == 'scale' and value < 0:
        raise ValueError('Negative scale')
    if operation == 'ramp' and (final is None or not isfinite(final) or not minimum <= final <= 127):
        raise ValueError('Invalid ramp endpoint')
    if operation == 'ramp' and end-start == 1 and value != final:
        raise ValueError('Passage too short for ramp')

    controls = {}
    if operation == 'contour':
        from bisect import bisect_right
        for tick, level in value:
            if not isfinite(tick) or not isfinite(level) or not minimum <= level <= 127:
                raise ValueError('Invalid contour point')
            controls[max(start, min(end-1, round(tick)))] = level
        if not controls:
            raise ValueError('Empty contour')
        positions = sorted(controls)
        controls.setdefault(start, controls[positions[0]])
        controls.setdefault(end-1, controls[positions[-1]])
        positions = sorted(controls)
        if len(positions) > MAX_RAMP_POINTS:
            positions = [positions[round(i*(len(positions)-1)/(MAX_RAMP_POINTS-1))] for i in range(MAX_RAMP_POINTS)]

    def transform(old, tick):
        if operation == 'set':
            new = value
        elif operation == 'scale':
            new = old * value
        elif operation == 'offset':
            new = old + value
        elif operation == 'contour':
            i = max(0, bisect_right(positions, tick)-1)
            a = positions[i]
            b = positions[min(i+1, len(positions)-1)]
            new = controls[a] if a == b else controls[a]+(controls[b]-controls[a])*(tick-a)/(b-a)
        else:
            new = value + (final-value)*(tick-start)/max(1,end-start-1)
        return _value(new, minimum)

    original = _bytes(midi)
    candidate = deepcopy(midi)
    entries = _entries(candidate)
    changed = False
    if parameter == 'velocity':
        for track in entries:
            for tick, _, msg in track:
                if (msg.type == 'note_on' and msg.velocity > 0
                        and msg.channel in channels and start <= tick < end):
                    new = transform(msg.velocity, tick)
                    if new != msg.velocity:
                        msg.velocity = new
                        changed = True
    else:
        cc, default = CONTROLLERS[parameter]
        for channel in channels:
            channel_tracks = [i for i, track in enumerate(entries)
                              if any(getattr(m, 'channel', None) == channel for _, _, m in track)]
            if not channel_tracks:
                continue
            # Reset All Controllers can alter prevailing state; reject rather than guess.
            if any(m.type == 'control_change' and m.channel == channel and m.control == 121
                   and t <= end for track in entries for t, _, m in track):
                raise ValueError('CC121 reset makes controller state ambiguous')
            events = sorted((t, i, j, m.value) for i, track in enumerate(entries)
                            for t, j, m in track if m.type == 'control_change'
                            and m.channel == channel and m.control == cc)
            effective = {0: default}
            for t, _, _, v in events:
                effective[t] = v
            def prevailing(tick):
                return effective[max(t for t in effective if t <= tick)]
            original_start = prevailing(start)
            original_end = prevailing(end)
            inside = {t: v for t, v in effective.items() if start < t < end}
            if operation in ('ramp', 'contour'):
                distance = end-start-1
                intervals = min(MAX_RAMP_POINTS-1, max(1, ceil(distance/max(1,midi.ticks_per_beat//8))))
                ticks = sorted({start+round(distance*i/intervals) for i in range(intervals+1)})
                if operation == 'contour':
                    remaining = MAX_RAMP_POINTS-len(positions)
                    ticks = sorted(set(positions) | {start+round(distance*i/(remaining+1)) for i in range(1,remaining+1)})
                proposed = {t: transform(0,t) for t in ticks}
            else:
                proposed = {start: transform(original_start,start)}
                if operation != 'set':
                    proposed.update({t: transform(v,t) for t,v in inside.items()})
            # Compare sounding state at all transition positions; preserve exact no-ops.
            if all(prevailing(t) == proposed[max(p for p in proposed if p <= t)]
                   for t in set(proposed)|set(inside)):
                continue
            changed = True
            for i, track in enumerate(entries):
                entries[i] = [(t,j,m) for t,j,m in track if not (
                    m.type == 'control_change' and m.channel == channel
                    and m.control == cc and start <= t < end)]
            if end < extent and not any(t == end for t,_,_,_ in events):
                proposed[end] = original_end
            destination = channel_tracks[0]
            for t,v in sorted(proposed.items()):
                entries[destination].append((t,-1,mido.Message('control_change',channel=channel,control=cc,value=v)))
    if not changed:
        return DynamicsPlan(original, original, parameter, channels, start, end)
    if parameter != 'velocity':
        for i, track in enumerate(entries):
            old_end = sum(m.time for m in candidate.tracks[i])
            normal = sorted((e for e in track if e[2].type != 'end_of_track'),key=lambda e:(e[0],e[1]))
            rebuilt = mido.MidiTrack()
            previous = 0
            for t,_,m in normal:
                rebuilt.append(m.copy(time=t-previous))
                previous = t
            rebuilt.append(mido.MetaMessage('end_of_track',time=max(old_end,previous)-previous))
            candidate.tracks[i] = rebuilt
    if composition_extent(candidate) != extent:
        raise RuntimeError('Dynamics edit changed composition extent')
    return DynamicsPlan(original, _bytes(candidate), parameter, channels, start, end)


def apply_dynamics_plan(midi, plan):
    if not isinstance(plan, DynamicsPlan):
        raise TypeError('Expected dynamics plan')
    if _bytes(midi) != plan.original:
        raise RuntimeError('Dynamics plan no longer matches source')
    if not plan.changed:
        return False
    candidate = mido.MidiFile(file=BytesIO(plan.proposed))
    midi.tracks[:] = candidate.tracks
    return True


@dataclass(frozen=True)
class DynamicsPoint:
    track: int
    index: int
    tick: int
    channel: int
    value: int
    pitch: int | None = None


def dynamics_points(midi, parameter):
    if parameter not in ('velocity', *CONTROLLERS):
        raise ValueError('Unknown parameter')
    result = []
    for i, track in enumerate(_entries(midi)):
        for tick, j, msg in track:
            if parameter == 'velocity' and msg.type == 'note_on' and msg.velocity:
                result.append(DynamicsPoint(i,j,tick,msg.channel,msg.velocity,msg.note))
            elif parameter != 'velocity' and msg.type == 'control_change' and msg.control == CONTROLLERS[parameter][0]:
                result.append(DynamicsPoint(i,j,tick,msg.channel,msg.value))
    return tuple(sorted(result,key=lambda p:(p.tick,p.track,p.index)))


def plan_dynamics_point(midi, parameter, channel, operation, target=None, tick=None, value=None):
    extent = composition_extent(midi)
    points = dynamics_points(midi, parameter)
    if not 0 <= channel <= 15 or operation not in ('insert','move','delete'):
        raise ValueError('Invalid point operation')
    velocity = parameter == 'velocity'
    if velocity and operation != 'move':
        raise ValueError('Note attacks can only change velocity')
    if operation != 'insert' and (target not in points or target.channel != channel):
        raise ValueError('Point no longer exists')
    neighbors = [p for p in points if p.channel == channel]
    if not velocity:
        if any(m.type == 'control_change' and m.channel == channel and m.control == 121 for tr in midi.tracks for m in tr):
            raise ValueError('Controller reset makes editing ambiguous')
        if target is not None and sum(p.tick == target.tick for p in neighbors) != 1:
            raise ValueError('Ambiguous controller events')
    if operation != 'delete':
        tick = target.tick if tick is None else round(tick)
        value = target.value if value is None else round(value)
        if not (0 <= tick < extent and (1 if velocity else 0) <= value <= 127):
            raise ValueError('Point outside valid range')
        if velocity and tick != target.tick:
            raise ValueError('Note positions cannot change')
        if not velocity:
            if any(p != target and p.tick == tick for p in neighbors):
                raise ValueError('Controller position occupied')
            if target is not None and any(min(tick,target.tick) < p.tick < max(tick,target.tick) for p in neighbors):
                raise ValueError('Cannot cross neighboring controller')
    original = _bytes(midi)
    candidate = deepcopy(midi)
    if operation == 'move' and tick == target.tick and value == target.value:
        return DynamicsPlan(original,original,parameter,(channel,),0,extent)
    if velocity:
        candidate.tracks[target.track][target.index].velocity = value
    else:
        entries = _entries(candidate)
        destination = target.track if target is not None else next((i for i,tr in enumerate(entries) if any(getattr(m,'channel',None)==channel for _,_,m in tr)),None)
        if destination is None:
            raise ValueError('Channel not present')
        old_end = sum(m.time for m in candidate.tracks[destination])
        rows = [(t,j,m) for t,j,m in entries[destination] if m.type != 'end_of_track' and (target is None or j != target.index)]
        if operation != 'delete':
            rows.append((tick,target.index if target is not None else -1,mido.Message('control_change',channel=channel,control=CONTROLLERS[parameter][0],value=value)))
        rebuilt = mido.MidiTrack(); previous = 0
        for t,j,m in sorted(rows,key=lambda r:(r[0],r[1])):
            rebuilt.append(m.copy(time=t-previous)); previous=t
        rebuilt.append(mido.MetaMessage('end_of_track',time=max(previous,old_end)-previous))
        candidate.tracks[destination] = rebuilt
    if composition_extent(candidate) != extent:
        raise RuntimeError('Composition extent changed')
    return DynamicsPlan(original,_bytes(candidate),parameter,(channel,),0,extent)
