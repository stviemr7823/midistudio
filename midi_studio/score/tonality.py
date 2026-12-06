"""Tonal interpretation of exact MIDI pitch-class evidence.

Weighting and chronological evidence remain separate
from library-derived tonal candidates.

No modulation or functional harmony is inferred.
"""

from __future__ import annotations

import math
from bisect import bisect_right

from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import Iterable

import numpy as np

from midi_studio.midi.measure_map import MeasureMap

from midi_studio.score.vertical import (
    VerticalObservation,
)


class TonalWeighting(StrEnum):

    FREQUENCY = "frequency"
    NOTE_DURATION = "note_duration"
    VERTICAL_DURATION = "vertical_duration"


class TonalStatus(StrEnum):

    INTERPRETED = "interpreted"
    NO_PITCHED_EVIDENCE = "no_pitched_evidence"
    UNIFORM_EVIDENCE = "uniform_evidence"
    LIBRARY_UNAVAILABLE = "library_unavailable"
    INTERPRETATION_FAILED = "interpretation_failed"


@dataclass(frozen=True, slots=True)
class TonalEvidence:

    start_tick: Fraction
    end_tick: Fraction

    weighting: TonalWeighting

    weights: tuple[Fraction, ...]

    @property
    def total_weight(self) -> Fraction:
        return sum(self.weights, Fraction(0))

    @property
    def pitch_classes_present(self) -> int:
        return sum(w > 0 for w in self.weights)


@dataclass(frozen=True, slots=True)
class TonalCandidate:

    tonic: str
    tonic_pc: int
    mode: str
    correlation: float


@dataclass(frozen=True, slots=True)
class TonalInterpretation:

    evidence: TonalEvidence
    status: TonalStatus

    candidates: tuple[TonalCandidate, ...] = ()

    library_version: str | None = None
    error: str | None = None

    @property
    def leading(self) -> TonalCandidate | None:

        return self.candidates[0] if self.candidates else None

    @property
    def margin(self) -> float | None:

        if len(self.candidates) < 2:
            return None

        return (
            self.candidates[0].correlation
            - self.candidates[1].correlation
        )


@dataclass(frozen=True, slots=True)
class TonalWindow:

    start_bar_1: int
    end_bar_1: int

    interpretation: TonalInterpretation


def collect_evidence(
    notes: np.ndarray,
    verticals: Iterable[VerticalObservation],
    *,
    start_tick: int | Fraction,
    end_tick: int | Fraction,
    weighting: TonalWeighting = TonalWeighting.VERTICAL_DURATION,
) -> TonalEvidence:
    """Collect pitched evidence within [start_tick, end_tick).

    Frequency counts onsets within the interval.
    Duration methods count overlapping note lifetimes.

    Percussion is excluded under the standard channel-10
    policy used by the existing vertical reconstruction.
    """

    weighting = TonalWeighting(weighting)

    start = Fraction(start_tick)
    end = Fraction(end_tick)

    if start < 0 or end < start:
        raise ValueError("Invalid tonal analysis interval")

    weights = [Fraction(0) for _ in range(12)]

    if start == end:
        return TonalEvidence(
            start, end, weighting, tuple(weights)
        )

    if weighting == TonalWeighting.VERTICAL_DURATION:

        for v in verticals:

            overlap = (
                min(end, v.end_tick)
                - max(start, v.start_tick)
            )

            if overlap <= 0:
                continue

            for pc in v.pitch_classes:
                weights[pc] += overlap

    else:

        for row in notes:

            if int(row["channel"]) == 9:
                continue

            onset = int(row["start_tick"])
            duration = int(row["duration_ticks"])

            if duration <= 0:
                continue

            pc = int(row["pitch"]) % 12

            if weighting == TonalWeighting.FREQUENCY:

                if start <= onset < end:
                    weights[pc] += 1

            else:

                overlap = (
                    min(end, onset + duration)
                    - max(start, onset)
                )

                if overlap > 0:
                    weights[pc] += overlap

    return TonalEvidence(
        start_tick=start,
        end_tick=end,
        weighting=weighting,
        weights=tuple(weights),
    )


def _load_library():

    import music21

    from music21 import note, stream

    return music21.__version__, note.Note, stream.Stream


def interpret_evidence(
    evidence: TonalEvidence,
) -> TonalInterpretation:
    """Return ranked tonal candidates from music21.

    Correlations are descriptive similarity coefficients,
    not calibrated confidence values.
    """

    weights = evidence.weights

    if len(weights) != 12 or any(w < 0 for w in weights):
        raise ValueError("Invalid pitch-class weights")

    total = evidence.total_weight

    if total == 0:

        return TonalInterpretation(
            evidence,
            TonalStatus.NO_PITCHED_EVIDENCE,
        )

    if all(w == weights[0] for w in weights):

        return TonalInterpretation(
            evidence,
            TonalStatus.UNIFORM_EVIDENCE,
        )

    try:

        version, note_factory, stream_factory = _load_library()

    except ImportError as exc:

        return TonalInterpretation(
            evidence,
            TonalStatus.LIBRARY_UNAVAILABLE,
            error=str(exc),
        )

    try:

        representation = stream_factory()

        # This is a weighted pitch-class representation,
        # not a chronological reconstruction of the score.

        for pc, weight in enumerate(weights):

            if weight <= 0:
                continue

            n = note_factory(60 + pc)

            n.quarterLength = Fraction(
                weight * 120 / total
            )

            representation.append(n)

        result = representation.analyze("key")

        candidates = tuple(sorted(
            (
                TonalCandidate(
                    tonic=c.tonic.name,
                    tonic_pc=int(c.tonic.pitchClass),
                    mode=c.mode,
                    correlation=float(
                        c.correlationCoefficient
                    ),
                )
                for c in (
                    result,
                    *result.alternateInterpretations,
                )
            ),
            key=lambda c: c.correlation,
            reverse=True,
        ))

        identities = {
            (c.tonic_pc, c.mode)
            for c in candidates
        }

        expected = {
            (pc, mode)
            for pc in range(12)
            for mode in ("major", "minor")
        }

        if (
            len(candidates) != 24
            or identities != expected
            or not all(
                math.isfinite(c.correlation)
                for c in candidates
            )
        ):
            raise ValueError(
                "Incomplete or invalid tonal candidate ranking"
            )

        return TonalInterpretation(
            evidence=evidence,
            status=TonalStatus.INTERPRETED,
            candidates=candidates,
            library_version=version,
        )

    except Exception as exc:

        return TonalInterpretation(
            evidence=evidence,
            status=TonalStatus.INTERPRETATION_FAILED,
            library_version=version,
            error=f"{type(exc).__name__}: {exc}",
        )


def analyze_interval(
    notes: np.ndarray,
    verticals: Iterable[VerticalObservation],
    *,
    start_tick: int | Fraction,
    end_tick: int | Fraction,
    weighting: TonalWeighting = TonalWeighting.VERTICAL_DURATION,
) -> TonalInterpretation:

    return interpret_evidence(
        collect_evidence(
            notes,
            verticals,
            start_tick=start_tick,
            end_tick=end_tick,
            weighting=weighting,
        )
    )


def analyze_global(
    notes: np.ndarray,
    verticals: Iterable[VerticalObservation],
    measure_map: MeasureMap,
    *,
    weighting: TonalWeighting = TonalWeighting.VERTICAL_DURATION,
) -> TonalInterpretation:

    return analyze_interval(
        notes,
        verticals,
        start_tick=0,
        end_tick=measure_map.total_ticks,
        weighting=weighting,
    )


def _vertical_measure_weights(verticals, measures):
    """Distribute exact vertical duration weights to intersecting measures."""
    ends = tuple(m.end_tick for m in measures)
    rows = [[Fraction(0) for _ in range(12)] for m in measures]
    for v in verticals:
        if not v.pitch_classes:
            continue
        i = bisect_right(ends, v.start_tick)
        while i < len(measures) and measures[i].start_tick < v.end_tick:
            m = measures[i]
            overlap = min(m.end_tick, v.end_tick) - max(m.start_tick, v.start_tick)
            if overlap > 0:
                for pc in v.pitch_classes:
                    rows[i][pc] += overlap
            i += 1
    return tuple(tuple(row) for row in rows)


def analyze_windows(
    notes: np.ndarray,
    verticals: Iterable[VerticalObservation],
    measure_map: MeasureMap,
    *,
    width: int = 8,
    advance: int = 1,
    weighting: TonalWeighting = TonalWeighting.VERTICAL_DURATION,
) -> tuple[TonalWindow, ...]:
    """Interpret complete measure windows.

    A score shorter than the requested width produces
    one window covering the available measures.

    The advance is measured in measures, not ticks.
    """

    if width <= 0 or advance <= 0:
        raise ValueError(
            "Window width and advance must be positive"
        )

    weighting = TonalWeighting(weighting)

    measures = measure_map.measures

    if not measures:
        return ()

    width = min(width, len(measures))

    # Only vertical-duration collection uses the optimized path.
    # Other weighting methods retain their original semantics.
    if weighting == TonalWeighting.VERTICAL_DURATION:
        measure_weights = _vertical_measure_weights(verticals, measures)
    else:
        verticals = tuple(verticals)
        measure_weights = (
            collect_evidence(
                notes, verticals,
                start_tick=measure.start_tick,
                end_tick=measure.end_tick,
                weighting=weighting,
            ).weights
            for measure in measures
        )

    prefix = [tuple(Fraction(0) for _ in range(12))]
    for weights in measure_weights:
        prefix.append(tuple(a + b for a, b in zip(prefix[-1], weights)))

    windows = []

    for left in range(
        0,
        len(measures) - width + 1,
        advance,
    ):

        right = left + width

        evidence = TonalEvidence(
            start_tick=measures[left].start_tick,
            end_tick=measures[right - 1].end_tick,
            weighting=weighting,
            weights=tuple(
                b - a
                for a, b in zip(
                    prefix[left],
                    prefix[right],
                )
            ),
        )

        windows.append(TonalWindow(
            start_bar_1=left + 1,
            end_bar_1=right,
            interpretation=interpret_evidence(evidence),
        ))

    return tuple(windows)
