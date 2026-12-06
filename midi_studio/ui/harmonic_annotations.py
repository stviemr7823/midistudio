"""Read-only viewport projection of prepared compact theory evidence."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from fractions import Fraction
from midi_studio.engine.theory_report import tick, tonal_label


@dataclass(frozen=True, slots=True)
class Annotation:
    start_tick: Fraction
    end_tick: Fraction
    kind: str
    label: str


class HarmonicAnnotations:
    """Snapshot of representative observations, never an analysis request."""
    def __init__(self, document):
        prepared = getattr(document, 'prepared_analysis', None)
        mapping = getattr(document, 'measure_map', None)
        evidence = getattr(prepared, 'evidence', None)
        rows = []
        if isinstance(evidence, dict) and mapping is not None:
            for passage in evidence.get('additional_theory', {}).get('harmonic_passages', []):
                for chord in passage.get('representative_chords', []):
                    try:
                        a, b = tick(chord['start_tick']), tick(chord['end_tick'])
                        label = chord['label']
                        if 0 <= a < b <= mapping.total_ticks and isinstance(label, str) and label.strip():
                            rows.append(Annotation(a, b, 'chord', label))
                    except (KeyError, TypeError, ValueError, ZeroDivisionError):
                        continue
            for window in evidence.get('tonal_windows', []):
                # Match the existing report's qualification policy. A ranked
                # candidate alone is not an established local key.
                if window.get('status') != 'qualified':
                    continue
                try:
                    first, last = window['start_measure'], window['end_measure']
                    if not (type(first) is int and type(last) is int and 1 <= first <= last <= len(mapping.measures)):
                        continue
                    label = tonal_label(window['candidates'][0])
                    a, b = mapping.measures[first-1].start_tick, mapping.measures[last-1].end_tick
                    if a < b:
                        rows.append(Annotation(a, b, 'key', label))
                except (KeyError, IndexError, TypeError, ValueError, AttributeError):
                    continue
        self.rows = tuple(sorted(set(rows), key=lambda r: (r.start_tick, r.end_tick, r.kind, r.label)))
        self._starts = tuple(r.start_tick for r in self.rows)
        ends = []
        for row in self.rows:
            ends.append(max(ends[-1], row.end_tick) if ends else row.end_tick)
        self._ends = tuple(ends)

    def visible(self, lower, upper):
        """Return intervals intersecting [lower, upper); retain true endpoints."""
        lo, hi = Fraction(lower), Fraction(upper)
        if hi <= lo:
            return ()
        first = bisect_right(self._ends, lo)
        last = bisect_left(self._starts, hi)
        return tuple(row for row in self.rows[first:last] if row.end_tick > lo)
