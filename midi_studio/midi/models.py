"""MIDI source evidence and chronological data types."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np


NOTE_DTYPE = np.dtype([
    ("channel", np.uint8),
    ("pitch", np.uint8),
    ("velocity", np.uint8),
    ("start_tick", np.int64),
    ("duration_ticks", np.int64),
    ("start_sec", np.float64),
    ("duration_sec", np.float64),
    ("bar", np.int32),
])


def empty_notes_array() -> np.ndarray:
    return np.zeros(0, dtype=NOTE_DTYPE)


@dataclass(slots=True)
class NoteEvent:
    channel: int
    pitch: int
    velocity: int
    start_tick: int
    duration_ticks: int
    start_sec: float
    duration_sec: float
    bar: int


@dataclass(slots=True)
class TempoPoint:
    tick: int
    time_sec: float
    bpm: float
    tempo_us: int  # microseconds per beat


@dataclass(slots=True)
class TimeSig:
    tick: int
    beat: float
    numerator: int
    denominator: int

    @property
    def signature(self) -> str:
        return f"{self.numerator}/{self.denominator}"


@dataclass(slots=True)
class KeySig:
    tick: int
    beat: float
    key: str
    detected: bool = False
    confidence: Optional[float] = None
