"""Immutable parsed MIDI inspection evidence."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class MidiEvent:
    track_index: int
    event_index: int
    absolute_tick: int
    delta_ticks: int
    message_type: str
    channel: int | None
    midi_port: int | None
    is_meta: bool
    payload: tuple[tuple[str, Any], ...]

    @property
    def identity(self) -> tuple[int, int]:
        return self.track_index, self.event_index

    def value(self, name: str, default=None):
        return dict(self.payload).get(name, default)


@dataclass(frozen=True, slots=True)
class TrackInventory:
    track_index: int
    name: str
    end_tick: int
    events: tuple[MidiEvent, ...]

    @property
    def event_count(self) -> int:
        return len(self.events)


@dataclass(frozen=True, slots=True)
class MidiInventory:
    midi_format: int
    timing_division: int
    tracks: tuple[TrackInventory, ...]

    @property
    def track_count(self) -> int:
        return len(self.tracks)

    @property
    def event_count(self) -> int:
        return sum(t.event_count for t in self.tracks)

    @property
    def timing_mode(self) -> str:
        if self.timing_division > 0:
            return "ppqn"
        if self.timing_division < 0:
            return "smpte"
        return "invalid"
