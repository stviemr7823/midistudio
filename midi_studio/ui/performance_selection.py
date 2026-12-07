"""Musical passage selection independent of Qt.

Ranges are half-open: [start_tick, end_tick).
"""

from dataclasses import dataclass
from fractions import Fraction
from math import isfinite
from bisect import bisect_left, bisect_right
from enum import Enum


class SnapMode(str, Enum):
    MEASURE = "measure"
    BEAT = "beat"
    SUBDIVISION = "subdivision"
    FREE = "free"


@dataclass(frozen=True, slots=True)
class PassageSelection:
    start_tick: Fraction
    end_tick: Fraction
    first_measure: int
    last_measure: int
    snap_mode: SnapMode = SnapMode.MEASURE

    def __post_init__(self):
        if not (
            0 <= self.start_tick < self.end_tick
        ):
            raise ValueError("Invalid passage bounds")

        if not (
            1 <= self.first_measure <= self.last_measure
        ):
            raise ValueError("Invalid measure labels")

    @property
    def label(self):
        if self.snap_mode != SnapMode.MEASURE:
            def format_tick(tick):
                if tick.denominator == 1:
                    return str(tick.numerator)

                return (
                    f"{tick.numerator}"
                    f"/{tick.denominator}"
                )

            bars = (
                f"Bar {self.first_measure}"
                if self.first_measure == self.last_measure
                else (
                    f"Bars {self.first_measure}"
                    f"–{self.last_measure}"
                )
            )

            return (
                f"{bars} · ticks "
                f"{format_tick(self.start_tick)}"
                f"–{format_tick(self.end_tick)}"
            )

        if self.first_measure == self.last_measure:
            return f"Bar {self.first_measure}"

        return (
            f"Bars {self.first_measure}"
            f"–{self.last_measure}"
        )

    def contains(self, tick):
        return self.start_tick <= tick < self.end_tick


def select_measures(
    measure_map,
    anchor_tick,
    current_tick,
):
    """Select complete measures touched by a gesture.

    Clicking within a measure selects that measure.
    Reverse dragging produces the same range.
    """

    if not all(isfinite(value) for value in (
        anchor_tick, current_tick
    )):
        raise ValueError("Invalid selection coordinates")

    measures = measure_map.measures

    if not measures:
        return None

    starts = [
        measure.start_tick
        for measure in measures
    ]

    def locate(tick):
        tick = max(0, tick)

        return min(
            len(measures) - 1,
            max(0, bisect_right(starts, tick) - 1),
        )

    anchor = locate(anchor_tick)
    current = locate(current_tick)

    first = min(anchor, current)
    last = max(anchor, current)

    start = Fraction(measures[first].start_tick)
    end = Fraction(measures[last].end_tick)

    if end <= start:
        return None

    return PassageSelection(
        start_tick=start,
        end_tick=end,
        first_measure=first + 1,
        last_measure=last + 1,
    )


def _validate_subdivision(subdivision):
    if subdivision not in (2, 4, 8):
        raise ValueError("Invalid beat subdivision")


def _finite_tick(tick):
    if not isfinite(tick):
        raise ValueError("Invalid musical position")

    return Fraction(tick)


def _snap_cell(
    measure_map,
    tick,
    mode,
    subdivision,
):
    """Return the rhythmic cell containing a position.

    Exact internal boundaries belong to the next cell.
    The terminal endpoint belongs to the final cell.
    """

    tick = _finite_tick(tick)
    mode = SnapMode(mode)

    _validate_subdivision(subdivision)

    if (
        measure_map.total_ticks <= 0
        or not measure_map.measures
    ):
        return None

    extent = Fraction(measure_map.total_ticks)

    tick = min(extent, max(Fraction(0), tick))

    if mode == SnapMode.FREE:
        step = Fraction(1)
        start = min(
            Fraction(int(tick)),
            extent - step,
        )

        start = max(Fraction(0), start)

        return (
            start,
            min(start + step, extent),
        )

    index = measure_map.tick_to_bar(tick)
    measure = measure_map.measures[index]

    start = Fraction(measure.start_tick)
    end = Fraction(measure.end_tick)

    if end <= start:
        return None

    if mode == SnapMode.MEASURE:
        return start, end

    step = Fraction(
        measure_map.ticks_per_beat * 4,
        measure.denominator,
    )

    if mode == SnapMode.SUBDIVISION:
        step /= subdivision

    length = end - start
    ratio = length / step

    cell_count = -(
        -ratio.numerator // ratio.denominator
    )

    cell = min(
        cell_count - 1,
        max(0, int((tick - start) // step)),
    )

    cell_start = start + cell * step
    cell_end = min(cell_start + step, end)

    return cell_start, cell_end


def select_passage(
    measure_map,
    anchor_tick,
    current_tick,
    mode=SnapMode.MEASURE,
    subdivision=2,
):
    """Select the complete rhythmic cells touched.

    Returns a half-open musical interval. Reverse
    dragging yields the same interval as forward
    dragging. Existing Measure-mode semantics
    are preserved.
    """

    mode = SnapMode(mode)

    _validate_subdivision(subdivision)

    if mode == SnapMode.MEASURE:
        return select_measures(
            measure_map,
            anchor_tick,
            current_tick,
        )

    a = _snap_cell(
        measure_map,
        anchor_tick,
        mode,
        subdivision,
    )

    b = _snap_cell(
        measure_map,
        current_tick,
        mode,
        subdivision,
    )

    if a is None or b is None:
        return None

    start = min(a[0], b[0])
    end = max(a[1], b[1])

    if end <= start:
        return None

    first = (
        measure_map.tick_to_bar(start) + 1
    )

    last = bisect_left(
        measure_map.bar_starts,
        end,
    )

    last = max(first, last)

    return PassageSelection(
        start_tick=start,
        end_tick=end,
        first_measure=first,
        last_measure=last,
        snap_mode=mode,
    )


def snap_tick(
    measure_map,
    tick,
    mode=SnapMode.MEASURE,
    subdivision=2,
):
    """Nearest musical grid position.

    Intended for later point-placement operations.
    Unlike passage selection, this returns a single
    position rather than the complete touched cell.

    Ties resolve toward the earlier position.
    """

    cell = _snap_cell(
        measure_map,
        tick,
        mode,
        subdivision,
    )

    if cell is None:
        return Fraction(0)

    position = _finite_tick(tick)

    start, end = cell

    if abs(position - start) <= abs(end - position):
        return start

    return end
