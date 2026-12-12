"""Resolve channel destinations without conflating tracks and MIDI ports."""
from .inventory import inspect_midi, iter_events
from .controller_initial import _port


def unique_channel_route(midi, channel):
    if type(channel) is not int or not 0 <= channel <= 15:
        raise ValueError("Invalid MIDI channel")
    events = [e for e in iter_events(inspect_midi(midi)) if e.channel == channel]
    if len({_port(e.midi_port) for e in events}) != 1:
        raise ValueError("Channel has no unique MIDI port; inspect the MIDI Event Map.")
    programs = [e for e in events if e.absolute_tick == 0 and e.message_type == 'program_change']
    choices = programs or events
    if len({e.track_index for e in choices}) != 1:
        raise ValueError("Channel has no unique initialization track; inspect the MIDI Event Map.")
    target = choices[0]
    return dict(track_index=target.track_index, channel=channel, midi_port=target.midi_port)
