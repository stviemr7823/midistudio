"""Deterministic musical measure mapping for PPQN MIDI files."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
from typing import Iterable


@dataclass(frozen=True, slots=True)
class Measure:
    index: int
    start_tick: Fraction
    end_tick: Fraction
    numerator: int
    denominator: int
    partial: bool

    @property
    def length_ticks(self) -> Fraction:
        return self.end_tick - self.start_tick


@dataclass(frozen=True, slots=True)
class MeasureMap:
    ticks_per_beat: int
    total_ticks: int
    measures: tuple[Measure, ...]
    _starts: tuple[Fraction, ...]

    @property
    def bar_count(self) -> int:
        return len(self.measures)

    @property
    def bar_starts(self) -> tuple[Fraction, ...]:
        return self._starts

    def tick_to_bar(self, tick: int | Fraction) -> int:
        """Return a zero-based measure index.

        Positions outside the score are clamped to its measure range.
        """
        tick = max(Fraction(0), Fraction(tick))
        index = bisect_right(self._starts, tick) - 1

        return max(0, min(index, self.bar_count - 1))

    def tick_to_bar_beat(
        self, tick: int | Fraction
    ) -> tuple[int, int]:
        """Return one-based measure and denominator-note beat."""
        tick = max(Fraction(0), Fraction(tick))
        index = self.tick_to_bar(tick)
        measure = self.measures[index]

        beat_length = Fraction(
            self.ticks_per_beat * 4,
            measure.denominator,
        )

        if tick >= measure.end_tick:
            # At the terminal endpoint, retain the last
            # occupied beat instead of inventing a new one.
            length = measure.length_ticks
            ratio = length / beat_length
            beat = max(1, -(-ratio.numerator // ratio.denominator))
        else:
            beat = int(
                (tick - measure.start_tick) // beat_length
            ) + 1

        return index + 1, min(beat, measure.numerator)

    def bar_start_tick(self, index: int) -> Fraction:
        if not 0 <= index < self.bar_count:
            raise IndexError("Measure index outside score")
        return self.measures[index].start_tick


def build_measure_map(
    ticks_per_beat: int,
    total_ticks: int,
    meter_events: Iterable[tuple[int, int, int]] = (),
) -> MeasureMap:
    """Build a measure map from (tick, numerator, denominator).

    A meter change interrupts an incomplete measure.
    Repeated identical meter declarations are ignored.
    Same-tick declarations use the last supplied value.
    """

    if ticks_per_beat <= 0:
        raise ValueError("Positive PPQN timing is required")

    if total_ticks < 0:
        raise ValueError("Total ticks cannot be negative")

    events: dict[int, tuple[int, int]] = {0: (4, 4)}

    for tick, numerator, denominator in meter_events:
        if tick < 0:
            raise ValueError("Negative meter event position")

        if numerator <= 0 or denominator <= 0:
            raise ValueError("Invalid time signature")

        if denominator & (denominator - 1):
            raise ValueError(
                "Meter denominator must be a power of two"
            )

        events[tick] = (numerator, denominator)

    # Normalize declarations into actual meter changes.
    changes: list[tuple[int, int, int]] = []

    for tick, (numerator, denominator) in sorted(events.items()):
        if tick > total_ticks:
            continue

        if changes and changes[-1][1:] == (
            numerator, denominator
        ):
            continue

        changes.append((tick, numerator, denominator))

    measures: list[Measure] = []

    def append_measure(
        start: Fraction,
        end: Fraction,
        numerator: int,
        denominator: int,
        partial: bool,
    ) -> None:
        measures.append(
            Measure(
                index=len(measures),
                start_tick=start,
                end_tick=end,
                numerator=numerator,
                denominator=denominator,
                partial=partial,
            )
        )

    for i, (tick, numerator, denominator) in enumerate(changes):
        start = Fraction(tick)

        next_tick = (
            changes[i + 1][0]
            if i + 1 < len(changes)
            else total_ticks
        )

        limit = Fraction(next_tick)

        nominal_length = Fraction(
            ticks_per_beat * 4 * numerator,
            denominator,
        )

        while start < limit:
            end = min(start + nominal_length, limit)

            append_measure(
                start,
                end,
                numerator,
                denominator,
                end - start != nominal_length,
            )

            start = end

    # Preserve the existing minimum-one-bar convention
    # for an empty document.
    if not measures:
        _, numerator, denominator = changes[0]

        append_measure(
            Fraction(0),
            Fraction(0),
            numerator,
            denominator,
            True,
        )

    frozen = tuple(measures)

    return MeasureMap(
        ticks_per_beat=ticks_per_beat,
        total_ticks=total_ticks,
        measures=frozen,
        _starts=tuple(m.start_tick for m in frozen),
    )
