"""Derived musical measurement data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from midi_studio.engine.note_activity import NoteActivity
from midi_studio.engine.melodic_measurement import MelodicMeasurement


@dataclass(slots=True)
class SectionSummary:
    section_id: str
    bars: str
    bar_start: int
    total_notes: int
    avg_velocity: float
    pitch_min: int
    pitch_max: int
    tracks: dict[str, int] = field(default_factory=dict)


@dataclass(slots=True)
class ChannelSummary:
    channel: int
    bank: int = 0
    program: int = 0
    gm_name: str = ""
    sf_name: Optional[str] = None
    patch_missing: bool = False
    family: str = "Unknown"
    note_count: int = 0
    pitch_min: int = 0
    pitch_max: int = 0
    avg_velocity: float = 0.0
    avg_interval: float = 0.0
    is_percussion: bool = False
    activity: Optional[NoteActivity] = None
    melodic: Optional[MelodicMeasurement] = None

    @property
    def display_name(self) -> str:
        return self.sf_name or self.gm_name or f"Channel {self.channel + 1}"
