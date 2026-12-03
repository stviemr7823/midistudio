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


@dataclass(slots=True)
class PresetEntry:
    bank: int
    program: int
    name: str
    source_path: Path


@dataclass
class SoundFontStack:
    """Ordered list of SoundFont/DLS paths (later entries override earlier ones)."""

    paths: list[Path] = field(default_factory=list)
    presets: dict[tuple[int, int], PresetEntry] = field(default_factory=dict)

    def resolve(self, bank: int, program: int) -> Optional[PresetEntry]:
        entry = self.presets.get((bank, program))
        if entry is None and bank != 0:
            entry = self.presets.get((0, program))
        return entry


@dataclass(slots=True)
class ReverbConfig:
    enabled: bool = True
    room_size: float = 0.2
    damping: float = 0.0
    width: float = 0.5
    level: float = 0.9


@dataclass(slots=True)
class ChorusConfig:
    enabled: bool = True
    voices: int = 3
    level: float = 2.0
    speed_hz: float = 0.3
    depth_ms: float = 8.0


@dataclass
class SynthConfig:
    """Shared FluidSynth configuration for both live playback and offline render."""

    soundfonts: list[str] = field(default_factory=list)
    sample_rate: int = 44100
    gain: float = 0.2
    polyphony: int = 256
    bank_mode: str = "gm"
    min_note_length_ms: int = 10
    midi_channels: int = 16
    dynamic_sample_loading: bool = False
    reverb: ReverbConfig = field(default_factory=ReverbConfig)
    chorus: ChorusConfig = field(default_factory=ChorusConfig)


@dataclass
class RenderOptions:
    """Offline batch render options (extends SynthConfig)."""

    out_dir: str = ""
    suffix: str = ""
    file_type: str = "wav"
    sample_format: str = "s16"
    endian: str = "auto"
    mp3_quality_label: str = "VBR V2 (~190 kbps)"
    interp_label: str = "Default (4th order)"
    verbose: bool = False
    extra_args: str = ""