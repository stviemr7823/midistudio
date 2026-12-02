"""Cached measure geometry, independent of Qt and OpenGL."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from midi_studio.engine.midi_reader import tick_to_seconds
from midi_studio.models import MidiDocument


@dataclass(frozen=True, slots=True)
class MeasureGeometry:
    indices: np.ndarray
    starts: np.ndarray
    ends: np.ndarray
    centers: np.ndarray

    def marker_range(
        self, lower: float, upper: float
    ) -> range:
        if upper < lower:
            return range(0)

        lo = int(np.searchsorted(
            self.starts, lower, side="left"
        ))
        hi = int(np.searchsorted(
            self.starts, upper, side="right"
        ))
        return range(lo, hi)

    def label_range(
        self, lower: float, upper: float
    ) -> range:
        if upper < lower:
            return range(0)

        lo = int(np.searchsorted(
            self.centers, lower, side="left"
        ))
        hi = int(np.searchsorted(
            self.centers, upper, side="right"
        ))
        return range(lo, hi)


def _freeze_geometry(
    indices, starts, ends
) -> MeasureGeometry:
    indices = np.array(indices, dtype=np.int64)
    starts = np.array(starts, dtype=np.float64)
    ends = np.array(ends, dtype=np.float64)
    centers = (starts + ends) * 0.5

    for array in (indices, starts, ends, centers):
        array.setflags(write=False)

    return MeasureGeometry(
        indices=indices,
        starts=starts,
        ends=ends,
        centers=centers,
    )


def build_measure_geometry(
    doc: Optional[MidiDocument],
) -> MeasureGeometry:
    if doc is None:
        return _freeze_geometry([], [], [])

    if doc.measure_map is not None:
        measures = doc.measure_map.measures

        def seconds(tick):
            return tick_to_seconds(
                tick,
                doc.tempo_map,
                doc.ticks_per_beat,
            )

        return _freeze_geometry(
            [m.index for m in measures],
            [seconds(m.start_tick) for m in measures],
            [seconds(m.end_tick) for m in measures],
        )

    # Compatibility for documents created without a measure map.
    bar_times: dict[int, float] = {}

    for note in doc.notes:
        index = int(note["bar"])
        sec = float(note["start_sec"])

        if index not in bar_times or sec < bar_times[index]:
            bar_times[index] = sec

    ordered = sorted(bar_times.items())

    if not ordered:
        return _freeze_geometry([], [], [])

    indices = [item[0] for item in ordered]
    starts = [item[1] for item in ordered]

    previous_duration = (
        starts[-1] - starts[-2]
        if len(starts) > 1
        else 2.0
    )

    ends = starts[1:] + [
        starts[-1] + max(0.5, previous_duration)
    ]

    return _freeze_geometry(indices, starts, ends)
