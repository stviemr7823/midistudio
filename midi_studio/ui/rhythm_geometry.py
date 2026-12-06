"""Tick-based rhythmic attack geometry, independent of Qt and analysis reports."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np


@dataclass(frozen=True, slots=True)
class RhythmLane:
    channel: int  # zero-based MIDI channel
    ticks: np.ndarray  # sorted unique int64 onset ticks, read-only

    def visible_ticks(self, lower: float, upper: float) -> np.ndarray:
        """Return attacks in the closed tick interval, without copying."""
        if upper < lower:
            return self.ticks[:0]
        lo = self.ticks.searchsorted(lower, side="left")
        hi = self.ticks.searchsorted(upper, side="right")
        return self.ticks[lo:hi]


@dataclass(frozen=True, slots=True)
class RhythmGeometry:
    lanes: tuple[RhythmLane, ...]

    def visible_lanes(self, visible: Sequence[bool]) -> tuple[RhythmLane, ...]:
        """Select lanes in MIDI channel order; preserve the underlying geometry."""
        if len(visible) != 16:
            raise ValueError("Expected 16 channel visibility flags")
        return tuple(lane for lane in self.lanes if visible[lane.channel])


def build_rhythm_geometry(notes: np.ndarray) -> RhythmGeometry:
    """Consolidate parsed note attacks by exact channel and tick.

    Uses the existing NOTE_DTYPE array, including percussion. No pitch,
    duration, velocity magnitude, tempo or analytical classification is used.
    Zero-velocity rows are excluded defensively.
    """
    if not len(notes):
        return RhythmGeometry(())
    channels = notes["channel"]
    attacks = notes["velocity"] > 0
    if np.any(channels[attacks] > 15):
        raise ValueError("Invalid MIDI channel")
    if np.any(notes["start_tick"][attacks] < 0):
        raise ValueError("Negative onset tick")
    lanes = []
    for channel in range(16):
        ticks = np.unique(notes["start_tick"][attacks & (channels == channel)])
        if ticks.size:
            ticks = ticks.astype(np.int64, copy=False)
            ticks.setflags(write=False)
            lanes.append(RhythmLane(channel, ticks))
    return RhythmGeometry(tuple(lanes))
