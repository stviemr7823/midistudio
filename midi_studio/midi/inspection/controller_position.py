"""Exact integer MIDI positions expressed in denominator-note beats."""
from fractions import Fraction
from math import ceil


def beat_bounds(measure, ppqn, beat, *, terminal=False):
    if not 1 <= beat <= measure.numerator or ppqn <= 0:
        raise ValueError("Invalid beat or PPQN")
    length = Fraction(ppqn * 4, measure.denominator)
    start = measure.start_tick + (beat - 1) * length
    stop = min(measure.end_tick, start + length)
    if start >= measure.end_tick and not (terminal and beat == 1 and start == measure.end_tick):
        raise ValueError("Beat outside measure")
    lo = ceil(start)
    hi = ceil(stop) - 1
    if terminal and stop == measure.end_tick and stop.denominator == 1:
        hi = int(stop)
    if hi < lo:
        raise ValueError("Beat has no integer MIDI ticks")
    return lo, hi


def positions(measure, ppqn, *, terminal=False):
    result = {}
    for beat in range(1, measure.numerator + 1):
        try:
            result[beat] = beat_bounds(measure, ppqn, beat, terminal=terminal)
        except ValueError:
            pass
    return result


def locate(measures, ppqn, tick):
    for i, measure in enumerate(measures):
        for beat, (lo, hi) in positions(measure, ppqn, terminal=i == len(measures)-1).items():
            if lo <= tick <= hi:
                return i, beat, tick-lo
    raise ValueError("Tick outside musical positions")
