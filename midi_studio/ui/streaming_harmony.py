"""Bounded, on-demand harmonic observations from existing staff geometry.

Single-owner processor. Construction performs no classification. The caller
advances only while Harmony is active; document replacement creates a new
processor. MIDI lifetimes, not acoustic sustain, define sounding notes.
"""
from bisect import bisect_right
from dataclasses import dataclass, replace
from fractions import Fraction

from midi_studio.score.vertical import VerticalObservation
from midi_studio.score.harmony import HarmonicObservation, classify_verticals
from midi_studio.midi.measure_map import MeasureMap
from midi_studio.ui.staff_geometry import StaffGeometry


@dataclass(frozen=True, slots=True)
class _MeasureBuffer:
    observations: tuple[HarmonicObservation, ...]
    starts: tuple[Fraction, ...]


class StreamingHarmony:
    def __init__(self, geometry: StaffGeometry, mapping: MeasureMap):
        self._geometry = geometry
        self._mapping = mapping
        self._buffers: dict[int, _MeasureBuffer] = {}

    @property
    def cached_indices(self) -> tuple[int, ...]:
        return tuple(sorted(self._buffers))

    def clear(self):
        self._buffers.clear()

    def _prepare(self, index: int) -> _MeasureBuffer:
        measure = self._mapping.measures[index]
        lo, hi = measure.start_tick, measure.end_tick
        # Simple and compound meters use their natural coarse beat count.
        # Irregular meters use three equal subdivisions of the nominal bar.
        n, d = measure.numerator, measure.denominator
        count = n // 3 if d >= 8 and n in (6, 9, 12) else n if n <= 4 else 3
        nominal = Fraction(self._mapping.ticks_per_beat * 4 * n, d)
        step = nominal / count
        starts = [lo + i * step for i in range(count) if lo + i * step < hi]
        notes = self._geometry.visible_notes(lo, hi, (True,) * 16)
        known = {(v.vertical.pitch_classes, None if v.vertical.bass_pitch is None
                  else v.vertical.bass_pitch % 12): v
                 for buffer in self._buffers.values() for v in buffer.observations}
        rows = []
        keys = []
        pending = {}
        for a, b in zip(starts, starts[1:] + [hi]):
            # Retain the lowest actual representative of each pitch class.
            unique = {}
            for note in notes:
                if note.start_tick <= a < note.end_tick:
                    pc = note.pitch % 12
                    unique[pc] = min(unique.get(pc, note.pitch), note.pitch)
            pitches = tuple(sorted(unique.values()))
            pcs = tuple(sorted(unique))
            bass = pitches[0] if pitches else None
            row = VerticalObservation(a, b, tuple(range(len(pitches))),
                                      pitches, pcs, bass, index + 1)
            key = (pcs, None if bass is None else bass % 12)
            rows.append(row)
            keys.append(key)
            if key not in known:
                pending.setdefault(key, row)
        if pending:
            known.update(zip(pending, classify_verticals(pending.values()).observations))
        result = tuple(replace(known[key], vertical=row) for key, row in zip(keys, rows))
        return _MeasureBuffer(result, tuple(v.vertical.start_tick for v in result))

    def advance(self, tick: int | Fraction | float) -> HarmonicObservation | None:
        """Return current observation, buffering current and next measure only.

        Repeated calls within one measure do not repeat classification. A seek
        discards all measures outside the new window. Endpoints are half-open.
        """
        if not 0 <= tick < self._mapping.total_ticks:
            self.clear()
            return None
        index = self._mapping.tick_to_bar(tick)
        wanted = range(index, min(index + 2, self._mapping.bar_count))
        for old in tuple(self._buffers):
            if old not in wanted:
                del self._buffers[old]
        for i in wanted:
            if i not in self._buffers:
                self._buffers[i] = self._prepare(i)
        buffer = self._buffers[index]
        pos = bisect_right(buffer.starts, tick) - 1
        return buffer.observations[pos] if pos >= 0 else None
