"""Enumerate safe destinations for an explicit Event Map route."""
from .controller_insert import plan_controller_insert
from .controller_initial import _port
from .controller_route import unique_channel_route
from .inventory import inspect_midi, iter_events


def insertion_plans(midi, *, channel, midi_port, controller, value, tick):
    route = dict(channel=channel, midi_port=midi_port, controller=controller, value=value, tick=tick)
    tracks = sorted({e.track_index for e in iter_events(inspect_midi(midi))
                     if e.channel == channel and _port(e.midi_port) == _port(midi_port)})
    plans, errors = [], []
    for track in tracks:
        try:
            plans.append(plan_controller_insert(midi, track_index=track, **route))
        except ValueError as exc:
            errors.append(str(exc))
    if not plans:
        raise ValueError(errors[0] if errors else 'No destination track for selected route')
    if tick == 0:
        try:
            preferred = unique_channel_route(midi, channel)
        except ValueError:
            pass
        else:
            matches = [p for p in plans if p.track_index == preferred['track_index']
                       and _port(p.midi_port) == _port(preferred['midi_port'])]
            if matches:
                return tuple(matches)
    return tuple(plans)
