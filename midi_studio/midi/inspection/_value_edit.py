"""Shared exact payload replacement for controller and program edits."""
from dataclasses import replace

from .inventory import inspect_midi


def replace_inventory_value(inventory, target, field, new_value):
    """Return expected evidence with exactly one payload field replaced."""
    track_index, event_index = target.identity
    payload = tuple((key, new_value if key == field else value)
                    for key, value in target.payload)
    tracks = list(inventory.tracks)
    track = tracks[track_index]
    events = list(track.events)
    events[event_index] = replace(target, payload=payload)
    tracks[track_index] = replace(track, events=tuple(events))
    return replace(inventory, tracks=tuple(tracks))


def apply_inventory_value(midi, target, field, new_value, expected, error):
    """Replace one message and restore it on verification failure."""
    track_index, event_index = target.identity
    track = midi.tracks[track_index]
    original = track[event_index]
    try:
        track[event_index] = original.copy(**{field: new_value})
        if inspect_midi(midi) != expected:
            raise RuntimeError(error)
    except BaseException:
        track[event_index] = original
        raise
    return True
