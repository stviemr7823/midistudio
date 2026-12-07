"""Deterministic General MIDI instrument substitution."""

from __future__ import annotations

import mido

from .working_copy import WorkingMidi


def _is_patch_event(message, channel: int) -> bool:
    if getattr(message, "channel", None) != channel:
        return False

    return (
        message.type == "program_change"
        or (
            message.type == "control_change"
            and message.control in (0, 32)
        )
    )


def _validate_selection(channel: int, program: int) -> None:
    if type(channel) is not int or not 0 <= channel <= 15:
        raise ValueError("Invalid MIDI channel")

    if type(program) is not int or not 0 <= program <= 127:
        raise ValueError("Invalid General MIDI program")

    if channel == 9:
        raise ValueError(
            "Percussion channel does not support melodic patch editing"
        )


def substitute_program(
    midi: mido.MidiFile,
    channel: int,
    program: int,
) -> None:
    """Assign one GM instrument throughout an occupied channel.

    Remove existing program and bank selections for the channel.
    Establish the selected bank and program at absolute tick zero.

    Preserve absolute event timing, track structure and all
    unrelated events.
    """
    _validate_selection(channel, program)

    if midi.type not in (0, 1):
        raise ValueError("Independent MIDI sequences are not supported")

    occupied = any(
        message.type == "note_on"
        and message.channel == channel
        and message.velocity > 0
        for track in midi.tracks
        for message in track
    )

    if not occupied:
        raise ValueError("Selected MIDI channel contains no notes")

    for track in midi.tracks:
        retained = []
        pending_ticks = 0

        for message in track:
            pending_ticks += message.time

            if _is_patch_event(message, channel):
                continue

            retained.append(
                message.copy(time=pending_ticks)
            )
            pending_ticks = 0

        if pending_ticks:
            retained.append(
                mido.MetaMessage(
                    "end_of_track",
                    time=pending_ticks,
                )
            )

        track[:] = retained

    # Put initialization in the first track, ahead of sounding
    # events at tick zero in synchronous MIDI files.
    initialization = [
        mido.Message(
            "control_change",
            channel=channel,
            control=0,
            value=0,
            time=0,
        ),
        mido.Message(
            "control_change",
            channel=channel,
            control=32,
            value=0,
            time=0,
        ),
        mido.Message(
            "program_change",
            channel=channel,
            program=program,
            time=0,
        ),
    ]

    midi.tracks[0][0:0] = initialization


def set_channel_patch(
    document: WorkingMidi,
    channel: int,
    program: int,
) -> bool:
    """Transactionally substitute a channel's instrument."""
    _validate_selection(channel, program)

    return document.edit(
        lambda midi: substitute_program(
            midi, channel, program
        ),
        label="Change Instrument",
    )
