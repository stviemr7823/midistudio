"""Shared data models for MIDI Studio."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np

from midi_studio.engine.measure_map import MeasureMap
from midi_studio.engine.note_activity import NoteActivity
from midi_studio.engine.melodic_measurement import MelodicMeasurement

from midi_studio.midi.models import (
    NOTE_DTYPE,
    empty_notes_array,
    NoteEvent,
    TempoPoint,
    TimeSig,
    KeySig,
)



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


@dataclass
class MidiDocument:
    filepath: Path
    raw_midi: Any  # mido.MidiFile
    format: int
    ticks_per_beat: int
    duration_seconds: float
    duration_bars: int
    total_notes: int = 0
    note_density: float = 0.0
    dynamic_range: dict[str, float] = field(default_factory=dict)
    tempo_map: list[TempoPoint] = field(default_factory=list)
    time_signatures: list[TimeSig] = field(default_factory=list)
    key_signatures: list[KeySig] = field(default_factory=list)
    channels: dict[int, ChannelSummary] = field(default_factory=dict)
    sections: list[SectionSummary] = field(default_factory=list)
    form_observations: list[str] = field(default_factory=list)
    brief_text: str = ""
    notes: np.ndarray = field(default_factory=empty_notes_array)
    errors: list[str] = field(default_factory=list)
    measure_map: Optional[MeasureMap] = None
    activity: Optional[NoteActivity] = None


from midi_studio.audio.models import (
    PresetEntry,
    SoundFontStack,
    ReverbConfig,
    ChorusConfig,
    SynthConfig,
    RenderOptions,
)
