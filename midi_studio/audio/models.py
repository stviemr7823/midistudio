"""SoundFont, synthesis and rendering data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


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
    effects: object = None  # immutable EffectsConfig snapshot, optional
    patch_assignments: dict = field(default_factory=dict)  # canonical MIDI path -> registry
    patch_soundfonts: tuple[str, ...] = ()  # playback defaults for assigned jobs
