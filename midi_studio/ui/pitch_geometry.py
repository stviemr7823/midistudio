"""Pure pitch-to-elevation geometry helpers for the 3D viewport."""

from __future__ import annotations

from dataclasses import dataclass

PITCH_MIN = 0
PITCH_MAX = 127
PITCH_FLOOR_Y = 0.15
PITCH_SPAN_Y = 4.20
REFERENCE_OCTAVE_NOTES: tuple[tuple[int, str], ...] = (
    (36, "C2"),
    (48, "C3"),
    (60, "C4"),
    (72, "C5"),
    (84, "C6"),
    (96, "C7"),
)


@dataclass(frozen=True, slots=True)
class PitchBarTransform:
    y_base: float
    thickness: float


def pitch_to_y(
    pitch: int,
    *,
    pitch_min: int = PITCH_MIN,
    pitch_max: int = PITCH_MAX,
    floor_y: float = PITCH_FLOOR_Y,
    span_y: float = PITCH_SPAN_Y,
) -> float:
    """Map a MIDI pitch deterministically onto vertical elevation Y."""
    clamped = max(pitch_min, min(pitch_max, int(pitch)))
    denom = max(1, pitch_max - pitch_min)
    norm = (clamped - pitch_min) / denom
    return floor_y + norm * span_y


def pitch_bar_transform(pitch: int, velocity: float) -> PitchBarTransform:
    """Return Y elevation and velocity-scaled bar thickness for Pitch Contour mode."""
    vel_norm = max(0.0, min(1.0, float(velocity) / 127.0))
    thickness = 0.08 + vel_norm * 0.34
    return PitchBarTransform(
        y_base=pitch_to_y(pitch),
        thickness=thickness,
    )