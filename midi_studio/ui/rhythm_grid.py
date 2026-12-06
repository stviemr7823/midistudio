"""Exact tick-based metrical grid for the rhythmic viewport."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from midi_studio.midi.measure_map import Measure, MeasureMap


@dataclass(frozen=True, slots=True)
class RhythmGridLine:
    tick: Fraction
    kind: Literal['measure', 'beat', 'subdivision']
    measure_number: int | None = None
    beat_number: int | None = None


def beat_grouping(measure: Measure) -> int:
    """Denominator units per beat; conservative conventional compound meters.

    Other signatures retain denominator pulses without inferred accents.
    """
    if measure.numerator in (6, 9, 12) and measure.denominator in (8, 16):
        return 3
    return 1


@dataclass(frozen=True, slots=True)
class RhythmGrid:
    measure_map: MeasureMap

    def visible_lines(self, lower: int | float | Fraction,
                      upper: int | float | Fraction, *,
                      subdivisions: bool = True) -> tuple[RhythmGridLine, ...]:
        """Closed window; generate only intersecting measures, no duplicate edges.

        The final boundary has no new measure or beat number. Partial bars
        end at the actual measure-map boundary, not the nominal meter length.
        """
        lo, hi = Fraction(lower), Fraction(upper)
        mm = self.measure_map
        if hi < lo or hi < 0 or lo > mm.total_ticks or not mm.measures:
            return ()
        first = max(0, bisect_right(mm.bar_starts, lo) - 1)
        last = bisect_right(mm.bar_starts, hi)
        lines: list[RhythmGridLine] = []
        for m in mm.measures[first:last]:
            start, end = m.start_tick, m.end_tick
            if lo <= start <= hi:
                lines.append(RhythmGridLine(start, 'measure', m.index + 1, 1))
            unit = Fraction(mm.ticks_per_beat * 4, m.denominator)
            group = beat_grouping(m)
            beat = unit * group
            step = unit if group == 3 else unit / 2
            if not subdivisions:
                step = beat
            # Start at the first interior grid point within the window.
            ratio = (lo - start) / step
            k = max(1, -(-ratio.numerator // ratio.denominator))
            while (tick := start + k * step) < end and tick <= hi:
                offset = k * step
                if offset % beat == 0:
                    lines.append(RhythmGridLine(tick, 'beat', m.index + 1,
                                                int(offset / beat) + 1))
                else:
                    lines.append(RhythmGridLine(tick, 'subdivision'))
                k += 1
        terminal = mm.measures[-1].end_tick
        if terminal > mm.measures[-1].start_tick and lo <= terminal <= hi:
            lines.append(RhythmGridLine(terminal, 'measure'))
        return tuple(lines)
