"""Tick-based geometry for the Performance Editor.

Independent of Qt, playback and elapsed-time conversion.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import isfinite

import numpy as np

from midi_studio.midi.measure_map import MeasureMap


@dataclass(frozen=True, slots=True)
class TickViewport:
    """A bounded, nonempty musical-time viewport."""

    start: float
    end: float
    total_ticks: float

    def __post_init__(self):
        values = (self.start, self.end, self.total_ticks)

        if not all(isfinite(v) for v in values):
            raise ValueError("Nonfinite viewport coordinates")

        if not 0 <= self.start < self.end <= self.total_ticks:
            raise ValueError("Invalid viewport bounds")

    @property
    def span(self) -> float:
        return self.end - self.start

    @classmethod
    def fit(cls, total_ticks: float) -> TickViewport:
        if not isfinite(total_ticks) or total_ticks < 0:
            raise ValueError("Invalid composition length")

        # An empty document retains a drawable viewport.
        extent = max(1.0, float(total_ticks))
        return cls(0.0, extent, extent)

    def tick_to_x(self, tick: float, width: float) -> float:
        if not isfinite(width) or width <= 0:
            raise ValueError("Invalid drawing width")

        return (tick - self.start) * width / self.span

    def x_to_tick(self, x: float, width: float) -> float:
        if not isfinite(width) or width <= 0:
            raise ValueError("Invalid drawing width")

        return self.start + x * self.span / width

    def pan(self, delta: float) -> TickViewport:
        if not isfinite(delta):
            raise ValueError("Invalid pan distance")

        start = min(
            max(0.0, self.start + delta),
            self.total_ticks - self.span,
        )

        return TickViewport(
            start,
            start + self.span,
            self.total_ticks,
        )

    def zoom(
        self,
        factor: float,
        anchor_tick: float,
        minimum_span: float = 1.0,
    ) -> TickViewport:
        if not all(isfinite(v) for v in (
            factor, anchor_tick, minimum_span
        )):
            raise ValueError("Invalid zoom coordinates")

        if factor <= 0 or minimum_span <= 0:
            raise ValueError("Invalid zoom factor or limit")

        anchor = min(
            self.end, max(self.start, anchor_tick)
        )

        relative = (anchor - self.start) / self.span

        span = min(
            self.total_ticks,
            max(minimum_span, self.span / factor),
        )

        start = min(
            max(0.0, anchor - relative * span),
            self.total_ticks - span,
        )

        return TickViewport(
            start, start + span, self.total_ticks
        )


@dataclass(frozen=True, slots=True)
class MusicalMarker:
    tick: Fraction
    measure: int
    beat: int

    @property
    def is_measure(self) -> bool:
        return self.beat == 1


def musical_markers(
    measure_map: MeasureMap,
    lower: float,
    upper: float,
) -> tuple[MusicalMarker, ...]:
    """Return visible denominator-note beat markers.

    Measure labels are one-based. No assumed common meter.
    Fractional measure and beat positions are preserved.
    """

    if not isfinite(lower) or not isfinite(upper):
        raise ValueError("Invalid marker range")

    if upper < lower or upper < 0:
        return ()

    lower = max(0, lower)

    if lower >= measure_map.total_ticks:
        return ()

    start_index = measure_map.tick_to_bar(lower)
    result = []

    for measure in measure_map.measures[start_index:]:
        if measure.start_tick > upper:
            break

        beat_length = Fraction(
            measure_map.ticks_per_beat * 4,
            measure.denominator,
        )

        for beat in range(measure.numerator):
            tick = measure.start_tick + beat * beat_length

            if tick >= measure.end_tick:
                break

            if lower <= tick <= upper:
                result.append(MusicalMarker(
                    tick=tick,
                    measure=measure.index + 1,
                    beat=beat + 1,
                ))

    return tuple(result)


@dataclass(frozen=True, slots=True)
class ChannelNoteIndex:
    """Cached interval index for a single channel.

    Indices refer to rows in the input note snapshot.
    They are not durable MIDI mutation identifiers.
    """

    rows: np.ndarray
    starts: np.ndarray
    ends: np.ndarray
    prefix_ends: np.ndarray

    def visible_rows(
        self,
        lower: float,
        upper: float,
    ) -> np.ndarray:
        """Query half-open viewport [lower, upper).

        Include positive-duration overlapping intervals and
        zero-duration attacks located inside the viewport.
        """

        if not isfinite(lower) or not isfinite(upper):
            raise ValueError("Invalid note query bounds")

        if upper <= lower:
            return self.rows[:0]

        hi = int(np.searchsorted(
            self.starts, upper, side="left"
        ))

        lo = int(np.searchsorted(
            self.prefix_ends, lower, side="left"
        ))

        if lo >= hi:
            return self.rows[:0]

        starts = self.starts[lo:hi]
        ends = self.ends[lo:hi]

        intersects = (
            (ends > lower)
            | ((starts == ends) & (starts >= lower))
        )

        return self.rows[lo:hi][intersects]


def build_note_indexes(
    notes: np.ndarray,
) -> dict[int, ChannelNoteIndex]:
    """Build once per document revision, not per paint."""

    if len(notes) == 0:
        return {}

    if np.any(notes["start_tick"] < 0):
        raise ValueError("Negative note onset")

    if np.any(notes["duration_ticks"] < 0):
        raise ValueError("Negative note duration")

    indexes = {}

    for channel in np.unique(notes["channel"]):
        rows = np.flatnonzero(
            notes["channel"] == channel
        )

        order = np.argsort(
            notes["start_tick"][rows],
            kind="stable",
        )

        rows = rows[order]

        starts = np.array(
            notes["start_tick"][rows],
            dtype=np.int64,
        )

        durations = np.array(
            notes["duration_ticks"][rows],
            dtype=np.int64,
        )

        if np.any(
            durations > np.iinfo(np.int64).max - starts
        ):
            raise ValueError("Note endpoint overflow")

        ends = starts + durations
        prefix_ends = np.maximum.accumulate(ends)

        for array in (
            rows, starts, ends, prefix_ends
        ):
            array.setflags(write=False)

        indexes[int(channel)] = ChannelNoteIndex(
            rows, starts, ends, prefix_ends
        )

    return indexes


def measure_viewport(
    measure_map,
    first_measure: int,
    measure_count: int,
    total_ticks=None,
) -> TickViewport:
    """Construct a viewport from actual measure boundaries.

    first_measure is zero-based. Changing meter and partial
    measures retain their original musical lengths.
    """

    if measure_count < 1:
        raise ValueError("Expected positive measure count")

    extent = (
        measure_map.total_ticks
        if total_ticks is None
        else total_ticks
    )

    fitted = TickViewport.fit(extent)

    measures = measure_map.measures

    if not measures:
        return fitted

    count = min(measure_count, len(measures))

    first = min(
        max(0, first_measure),
        len(measures) - count,
    )

    last = first + count - 1

    start = float(measures[first].start_tick)
    end = float(measures[last].end_tick)

    end = min(end, fitted.total_ticks)

    if end <= start:
        return fitted

    return TickViewport(
        start, end, fitted.total_ticks
    )
