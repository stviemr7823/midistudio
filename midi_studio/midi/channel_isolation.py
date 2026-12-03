"""Channel-isolated MIDI derivation.

Preserve original event chronology, controller instructions
and all non-note events. Do not modify the original MIDI.
"""

from collections import Counter

import mido

NOTE_EVENTS = {"note_on","note_off"}


def event_records(mid):
    records = []

    for track_index,track in enumerate(mid.tracks):

        tick = 0

        for message in track:
            tick += message.time

            records.append((
                track_index,
                tick,
                message.copy(time=0),
            ))

    return records


def inventory(mid):

    counts = Counter()
    programs = {}
    tracks = {}

    for track_index,tick,message in event_records(mid):

        if not hasattr(message,"channel"):
            continue

        channel = message.channel

        tracks.setdefault(channel,set()).add(
            track_index
        )

        if message.type=="program_change":

            programs.setdefault(channel,[]).append({
                "track":track_index,
                "tick":tick,
                "program":message.program,
            })

        if (
            message.type=="note_on"
            and message.velocity>0
        ):
            counts[channel] += 1

    return {
        channel:{
            "channel":channel,
            "display_channel":channel+1,
            "note_on_count":count,
            "program_events":programs.get(
                channel,[]
            ),
            "tracks":sorted(tracks[channel]),
            "gm_percussion_channel":channel==9,
        }
        for channel,count in sorted(counts.items())
    }


def _isolate(original,channel=None):
    """None is the unmodified round-trip control."""

    result = mido.MidiFile(
        type=original.type,
        ticks_per_beat=original.ticks_per_beat,
        charset=original.charset,
    )

    for source in original.tracks:

        target = mido.MidiTrack()
        result.tracks.append(target)

        pending = 0

        for message in source:

            pending += message.time

            suppress = (
                channel is not None
                and message.type in NOTE_EVENTS
                and message.channel!=channel
            )

            if suppress:
                continue

            target.append(
                message.copy(time=pending)
            )

            pending = 0

        if pending:
            target.append(
                mido.MetaMessage(
                    "end_of_track",time=pending
                )
            )

    return result



def validate_selection(original,channel):

    if original.type not in (0,1):
        raise ValueError("Synchronous MIDI type required")

    if original.ticks_per_beat <= 0:
        raise ValueError("Positive PPQN required")

    if channel is not None:

        if type(channel) is not int or not 0 <= channel <= 15:
            raise ValueError("Invalid MIDI channel")

        if channel not in inventory(original):
            raise ValueError("Channel has no note-on events")


def isolate(original,channel=None):

    validate_selection(original,channel)

    return _isolate(original,channel)


def verify(original,derived,channel=None):

    validate_selection(original,channel)

    if original.type != derived.type:
        raise ValueError("MIDI type changed")

    if original.ticks_per_beat != derived.ticks_per_beat:
        raise ValueError("MIDI division changed")

    if len(original.tracks) != len(derived.tracks):
        raise ValueError("MIDI track count changed")

    for a,b in zip(original.tracks,derived.tracks):

        if sum(m.time for m in a) != sum(m.time for m in b):
            raise ValueError("Track duration changed")

    expected = [
        record
        for record in event_records(original)
        if not (
            channel is not None
            and record[2].type in NOTE_EVENTS
            and record[2].channel != channel
        )
    ]

    if expected != event_records(derived):
        raise ValueError("Retained MIDI events changed")

    if abs(original.length-derived.length) >= 1e-8:
        raise ValueError("MIDI duration changed")
