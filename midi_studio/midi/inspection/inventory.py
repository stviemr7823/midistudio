"""Read-only inventory of parsed Standard MIDI File messages."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, Iterator

import mido

from .models import MidiEvent, MidiInventory, TrackInventory


def _freeze(value: Any) -> Any:
    """Convert parsed payload containers to immutable values."""

    if isinstance(value, dict):
        return tuple(
            (key, _freeze(item))
            for key, item in sorted(value.items())
        )

    if isinstance(value, (list, tuple, bytes, bytearray)):
        return tuple(_freeze(item) for item in value)

    if value is None or isinstance(
        value, (str, int, float, bool)
    ):
        return value

    raise TypeError(
        f"Unsupported MIDI payload value: {type(value)!r}"
    )


def inspect_midi(mid: mido.MidiFile) -> MidiInventory:
    """Preserve every parsed message in original track order."""

    tracks = []

    for ti, track in enumerate(mid.tracks):
        absolute_tick = 0
        midi_port = None
        events = []

        for ei, msg in enumerate(track):
            delta_ticks = msg.time

            if (
                not isinstance(delta_ticks, int)
                or delta_ticks < 0
            ):
                raise ValueError(
                    f"Invalid delta ticks: track={ti}, "
                    f"event={ei}, value={delta_ticks!r}"
                )

            absolute_tick += delta_ticks

            if msg.type == "midi_port":
                midi_port = msg.port

            attributes = msg.dict()

            # These attributes have dedicated record fields.
            attributes.pop("type", None)
            attributes.pop("time", None)
            attributes.pop("channel", None)

            event = MidiEvent(
                track_index=ti,
                event_index=ei,
                absolute_tick=absolute_tick,
                delta_ticks=delta_ticks,
                message_type=msg.type,
                channel=getattr(msg, "channel", None),
                midi_port=midi_port,
                is_meta=bool(msg.is_meta),
                payload=_freeze(attributes),
            )

            events.append(event)

        tracks.append(
            TrackInventory(
                track_index=ti,
                name=track.name,
                end_tick=absolute_tick,
                events=tuple(events),
            )
        )

    return MidiInventory(
        midi_format=mid.type,
        timing_division=mid.ticks_per_beat,
        tracks=tuple(tracks),
    )


def inspect_file(path: str | Path) -> MidiInventory:
    """Load and inspect a MIDI file without modifying it."""

    return inspect_midi(mido.MidiFile(str(path)))


def iter_events(
    inventory: MidiInventory,
) -> Iterator[MidiEvent]:
    """Yield events in original track order."""

    for track in inventory.tracks:
        yield from track.events


def chronological_events(
    inventory: MidiInventory,
) -> tuple[MidiEvent, ...]:
    """Return a reproducible chronological ordering.

    Format-2 tracks are asynchronous and must not be
    represented as a single shared performance timeline.
    """

    if inventory.midi_format == 2:
        raise ValueError(
            "Format-2 MIDI has independent track timelines"
        )

    return tuple(
        sorted(
            iter_events(inventory),
            key=lambda event: (
                event.absolute_tick,
                event.track_index,
                event.event_index,
            ),
        )
    )


def message_counts(inventory: MidiInventory) -> Counter:
    return Counter(
        event.message_type
        for event in iter_events(inventory)
    )


def controller_counts(inventory: MidiInventory) -> Counter:
    return Counter(
        event.value("control")
        for event in iter_events(inventory)
        if event.message_type == "control_change"
    )


def event_at(inventory: MidiInventory, identity) -> MidiEvent:
    """Resolve physical track and event indices for exact editing."""

    track, index = identity

    if (
        not 0 <= track < len(inventory.tracks)
        or not 0 <= index
            < len(inventory.tracks[track].events)
    ):

        raise RuntimeError(
            "Selected MIDI event no longer exists"
        )

    return inventory.tracks[track].events[index]
