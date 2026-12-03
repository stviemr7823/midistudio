"""Content identity for canonical dry analytical rendering.

The analytical realization preserves MIDI performance data
and the selected SoundFont stack, but disables additional
reverb, chorus and post-processing.

Identity is independent of source and destination paths.
"""
from __future__ import annotations

import hashlib
import json
import math

from dataclasses import dataclass, asdict
from pathlib import Path

from midi_studio.audio.models import (
    SynthConfig,
    RenderOptions,
    ReverbConfig,
    ChorusConfig,
)


RENDER_POLICY_VERSION = 1


@dataclass(frozen=True, slots=True)
class FileIdentity:
    path: str
    size: int
    sha256: str

    def content(self):
        return {
            "size": self.size,
            "sha256": self.sha256,
        }


def fingerprint_file(path: Path) -> FileIdentity:
    """Hash complete contents, rejecting observable changes
    during the fingerprint operation.
    """
    resolved = Path(path).resolve(strict=True)

    if not resolved.is_file():
        raise ValueError(f"Not a regular file: {resolved}")

    before = resolved.stat()

    with resolved.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()

    after = resolved.stat()

    def stamp(s):
        return (
            s.st_dev,
            s.st_ino,
            s.st_size,
            s.st_mtime_ns,
            s.st_ctime_ns,
        )

    if stamp(before) != stamp(after):
        raise RuntimeError(
            f"File changed during fingerprinting: {resolved}"
        )

    return FileIdentity(
        str(resolved),
        after.st_size,
        digest,
    )


@dataclass(frozen=True, slots=True)
class DryRenderSettings:
    sample_rate: int = 44100
    gain: float = 0.2
    polyphony: int = 256
    bank_mode: str = "gm"
    min_note_length_ms: int = 10
    midi_channels: int = 16
    dynamic_sample_loading: bool = False

    def __post_init__(self):
        if (
            type(self.sample_rate) is not int
            or not 8000 <= self.sample_rate <= 96000
        ):
            raise ValueError("Invalid analytical sample rate")

        if not math.isfinite(self.gain) or not 0 <= self.gain <= 10:
            raise ValueError("Invalid synthesis gain")

        if type(self.polyphony) is not int or self.polyphony < 1:
            raise ValueError("Invalid polyphony")

        if self.bank_mode not in ("gm", "gs", "xg", "mma"):
            raise ValueError("Invalid MIDI bank mode")

        if (
            type(self.min_note_length_ms) is not int
            or self.min_note_length_ms < 0
        ):
            raise ValueError("Invalid minimum note length")

        if (
            type(self.midi_channels) is not int
            or self.midi_channels < 16
            or self.midi_channels % 16
        ):
            raise ValueError("Invalid MIDI channel count")

        if type(self.dynamic_sample_loading) is not bool:
            raise ValueError("Invalid sample loading setting")

    @classmethod
    def from_synth(cls, synth: SynthConfig):
        """Copy relevant synthesis settings, ignoring effects."""
        return cls(
            sample_rate=synth.sample_rate,
            gain=float(synth.gain),
            polyphony=synth.polyphony,
            bank_mode=synth.bank_mode,
            min_note_length_ms=synth.min_note_length_ms,
            midi_channels=synth.midi_channels,
            dynamic_sample_loading=synth.dynamic_sample_loading,
        )

    def effective_settings(self):
        values = asdict(self)

        # Existing batch renderer expresses gain using :g.
        # Identify the effective value sent to FluidSynth.
        values["gain"] = float(f"{self.gain:g}")

        return values

    def synth_config(self, soundfonts):
        return SynthConfig(
            soundfonts=[str(p) for p in soundfonts],
            **self.effective_settings(),
            reverb=ReverbConfig(enabled=False),
            chorus=ChorusConfig(enabled=False),
        )

    @staticmethod
    def render_options(out_dir="", suffix=""):
        return RenderOptions(
            out_dir=str(out_dir),
            suffix=suffix,
            file_type="wav",
            sample_format="s16",
            endian="little",
            interp_label="Default (4th order)",
            verbose=False,
            extra_args="",
        )


@dataclass(frozen=True, slots=True)
class DryRenderIdentity:
    midi: FileIdentity
    soundfonts: tuple[FileIdentity, ...]
    renderer_version: str
    settings: DryRenderSettings

    def __post_init__(self):
        if not self.soundfonts:
            raise ValueError("A SoundFont stack is required")

        if not self.renderer_version.strip():
            raise ValueError("Renderer version is required")

    def payload(self):
        """Canonical identity excludes source/output locations."""
        return {
            "policy_version": RENDER_POLICY_VERSION,
            "purpose": "dry_acoustic_analysis",
            "renderer": {
                "name": "FluidSynth",
                "version": self.renderer_version,
            },
            "midi": self.midi.content(),
            "soundfonts": [
                sf.content() for sf in self.soundfonts
            ],
            "synthesis": self.settings.effective_settings(),
            "effects": {
                "reverb": False,
                "chorus": False,
                "post_processing": False,
            },
            "output": {
                "container": "wav",
                "sample_format": "s16",
                "channels": 2,
                "endian": "little",
                "interpolation": "default",
                "normalization": False,
                "trim_tail": False,
            },
        }

    @property
    def key(self):
        canonical = json.dumps(
            self.payload(),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")

        return hashlib.sha256(canonical).hexdigest()

    def metadata(self):
        return {
            "key": self.key,
            "identity": self.payload(),
            "provenance": {
                "midi": asdict(self.midi),
                "soundfonts": [
                    asdict(sf) for sf in self.soundfonts
                ],
            },
        }

    def synth_config(self):
        return self.settings.synth_config(
            sf.path for sf in self.soundfonts
        )

    def verify_inputs(self):
        """Recheck input contents before publishing a render."""
        current_midi = fingerprint_file(Path(self.midi.path))

        if current_midi.content() != self.midi.content():
            raise RuntimeError("MIDI content changed")

        for sf in self.soundfonts:
            current = fingerprint_file(Path(sf.path))

            if current.content() != sf.content():
                raise RuntimeError(
                    f"SoundFont content changed: {sf.path}"
                )

        return True


def identify_dry_render(
    midi_path: Path,
    synth: SynthConfig,
    renderer_version: str,
) -> DryRenderIdentity:
    """Snapshot source contents and effective synthesis settings."""

    settings = DryRenderSettings.from_synth(synth)

    if not synth.soundfonts:
        raise ValueError("A SoundFont stack is required")

    version = renderer_version.strip()

    if not version:
        raise ValueError("Renderer version is required")

    return DryRenderIdentity(
        midi=fingerprint_file(midi_path),
        soundfonts=tuple(
            fingerprint_file(Path(p))
            for p in synth.soundfonts
        ),
        renderer_version=version,
        settings=settings,
    )
