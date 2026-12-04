"""On-demand exact measure harmony; single-owner, bounded in-memory cache."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from operator import index as integer_index

from midi_studio.midi.measure_map import MeasureMap
from midi_studio.score.vertical import VerticalObservation
from midi_studio.score.harmony import HarmonicAnalysis, classify_verticals
from midi_studio.score.harmonic_progressions import HarmonicRun, build_timelines


@dataclass(frozen=True, slots=True)
class MeasureHarmony:
    measure_index: int
    analysis: HarmonicAnalysis
    runs: tuple[HarmonicRun, ...]

    @property
    def verticals(self) -> tuple[VerticalObservation, ...]:
        return tuple(o.vertical for o in self.analysis.observations)


class MeasureHarmonyEvaluator:
    """Snapshot note lifetimes once; evaluate zero-based measures lazily.

    Own this instance in one worker. No concurrent access is supported.
    Observation indices in runs refer to this measure's analysis; note
    indices refer to the original input rows. No tonal function is inferred.
    """

    def __init__(self, notes, mapping: MeasureMap, *, cache_capacity: int = 128):
        capacity = integer_index(cache_capacity)
        if capacity < 0:
            raise ValueError("Negative cache capacity")
        self._capacity = capacity
        self.mapping = mapping
        starts = mapping.bar_starts
        members = [[] for _ in mapping.measures]
        for i, row in enumerate(notes):
            if int(row["channel"]) == 9:
                continue
            a = int(row["start_tick"])
            duration = int(row["duration_ticks"])
            if duration == 0:
                continue
            b = a + duration
            pitch = int(row["pitch"])
            if duration < 0 or a < 0 or b > mapping.total_ticks:
                raise ValueError("Invalid note lifetime")
            if not 0 <= pitch <= 127:
                raise ValueError("Invalid MIDI pitch")
            first = max(0, bisect_right(starts, a) - 1)
            last = min(len(members), bisect_left(starts, b))
            for j in range(first, last):
                members[j].append((i, a, b, pitch))
        self.members = tuple(tuple(m) for m in members)
        self._cache: OrderedDict[int, MeasureHarmony] = OrderedDict()

    def _check_index(self, index):
        index = integer_index(index)
        if not 0 <= index < len(self.members):
            raise IndexError("Measure index outside score")
        return index

    @property
    def cached_indices(self) -> tuple[int, ...]:
        """Least to most recently used."""
        return tuple(self._cache)

    def clear_cache(self):
        self._cache.clear()

    def verticals(self, index):

        self._check_index(index)
        measure = self.mapping.measures[index]
        left = measure.start_tick
        right = measure.end_tick

        if right <= left:
            return ()

        starts = defaultdict(list)
        ends = defaultdict(list)
        pitches = {}

        for i, a, b, pitch in self.members[index]:

            a = max(a, left)
            b = min(b, right)

            if a >= b:
                continue

            starts[a].append(i)
            ends[b].append(i)
            pitches[i] = pitch

        boundaries = sorted(
            {left, right}
            | starts.keys()
            | ends.keys()
        )

        active = set()
        output = []

        for a, b in zip(
            boundaries, boundaries[1:]
        ):

            active.difference_update(
                ends.get(a, ())
            )

            active.update(
                starts.get(a, ())
            )

            indices = tuple(sorted(active))

            sounding = tuple(sorted(
                pitches[i] for i in indices
            ))

            output.append(VerticalObservation(
                start_tick=a,
                end_tick=b,
                note_indices=indices,
                pitches=sounding,
                pitch_classes=tuple(sorted({
                    p % 12 for p in sounding
                })),
                bass_pitch=(
                    sounding[0] if sounding else None
                ),
                bar_1=index + 1,
            ))

        return tuple(output)

    def evaluate(self, index: int) -> MeasureHarmony:
        index = self._check_index(index)
        if index in self._cache:
            self._cache.move_to_end(index)
            return self._cache[index]
        analysis = classify_verticals(self.verticals(index))
        result = MeasureHarmony(index, analysis, build_timelines(analysis).interpreted)
        # Transient classifier failures must not become permanent cache entries.
        if self._capacity and not analysis.failed_observations:
            self._cache[index] = result
            if len(self._cache) > self._capacity:
                self._cache.popitem(last=False)
        return result
