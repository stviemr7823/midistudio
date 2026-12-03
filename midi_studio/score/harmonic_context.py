"""Conditional harmonic descriptions in supplied tonal contexts.

Descriptions are relative to tonal candidates, not assertions
of established harmonic function.

Source harmonic observations and tonal windows remain intact.
No modulation, cadence, ornament or segmentation inference
is performed here.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import Iterable

from midi_studio.score.harmony import (
    HarmonicAnalysis,
    HarmonicObservation,
    HarmonyStatus,
)

from midi_studio.score.tonality import (
    TonalCandidate,
    TonalWindow,
)


class ContextStatus(StrEnum):

    NOT_CLASSIFIED = "not_classified"
    NO_WINDOW = "no_window"
    NO_CANDIDATE = "no_candidate"
    DESCRIBED = "described"
    PARTIAL = "partial"
    FAILED = "failed"
    LIBRARY_UNAVAILABLE = "library_unavailable"


class DescriptionStatus(StrEnum):

    DESCRIBED = "described"
    FAILED = "failed"
    LIBRARY_UNAVAILABLE = "library_unavailable"


@dataclass(frozen=True, slots=True)
class WindowAssociation:

    window_index: int
    window: TonalWindow
    overlap_ticks: Fraction


@dataclass(frozen=True, slots=True)
class RomanDescription:

    input_pitches: tuple[int, ...]

    figure: str
    roman_numeral: str
    scale_degree: int
    quality: str
    inversion: int

    input_spelling: tuple[str, ...]
    result_spelling: tuple[str, ...]

    input_pitch_classes: tuple[int, ...]
    result_pitch_classes: tuple[int, ...]

    input_root_pc: int | None
    result_root_pc: int | None

    input_bass_pc: int | None
    result_bass_pc: int | None

    secondary_figure: str | None

    @property
    def pitch_class_parity(self) -> bool:

        return (
            self.input_pitch_classes
            == self.result_pitch_classes
        )

    @property
    def root_parity(self) -> bool:

        return self.input_root_pc == self.result_root_pc

    @property
    def bass_parity(self) -> bool:

        return self.input_bass_pc == self.result_bass_pc


@dataclass(frozen=True, slots=True)
class CandidateDescription:

    rank: int
    candidate: TonalCandidate
    status: DescriptionStatus

    description: RomanDescription | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ContextualObservation:

    harmonic_index: int
    harmonic: HarmonicObservation
    status: ContextStatus

    association: WindowAssociation | None = None

    descriptions: tuple[CandidateDescription, ...] = ()


@dataclass(frozen=True, slots=True)
class HarmonicContextAnalysis:

    harmony: HarmonicAnalysis
    windows: tuple[TonalWindow, ...]

    observations: tuple[ContextualObservation, ...]

    candidate_limit: int
    library_version: str | None

    requests: int
    library_calls: int
    cache_hits: int
    unavailable_requests: int

    @property
    def successful_descriptions(self) -> int:

        return sum(
            d.status == DescriptionStatus.DESCRIBED
            for o in self.observations
            for d in o.descriptions
        )

    @property
    def failed_descriptions(self) -> int:

        return sum(
            d.status == DescriptionStatus.FAILED
            for o in self.observations
            for d in o.descriptions
        )


def associate_window(
    start_tick: int | Fraction,
    end_tick: int | Fraction,
    windows: Iterable[TonalWindow],
) -> WindowAssociation | None:
    """Select greatest positive chronological overlap.

    Resolve ties by nearest temporal center, earliest
    window start, then original window index.

    Candidate contents do not affect selection.
    """

    start = Fraction(start_tick)
    end = Fraction(end_tick)

    if start < 0 or end < start:
        raise ValueError("Invalid observation interval")

    if start == end:
        return None

    best_order = None
    best = None

    for i, window in enumerate(windows):

        evidence = window.interpretation.evidence

        a = Fraction(evidence.start_tick)
        b = Fraction(evidence.end_tick)

        overlap = min(end, b) - max(start, a)

        if overlap <= 0:
            continue

        distance = abs(
            (start + end) - (a + b)
        )

        order = (
            -overlap,
            distance,
            a,
            i,
        )

        if best_order is None or order < best_order:

            best_order = order

            best = WindowAssociation(
                window_index=i,
                window=window,
                overlap_ticks=overlap,
            )

    return best


def _load_library():

    import music21
    from music21 import chord, key, roman

    return (
        music21.__version__,
        chord.Chord,
        key.Key,
        roman.romanNumeralFromChord,
    )


def _pitch_class(pitch):

    return (
        None
        if pitch is None
        else int(pitch.pitchClass)
    )


def _describe(
    pitches: tuple[int, ...],
    candidate: TonalCandidate,
    chord_factory,
    key_factory,
    roman_factory,
) -> RomanDescription:

    c = chord_factory(list(pitches))

    recovered = tuple(sorted(
        int(p.midi) for p in c.pitches
    ))

    if recovered != pitches:

        raise ValueError(
            "Library altered supplied MIDI pitches"
        )

    k = key_factory(
        candidate.tonic,
        candidate.mode,
    )

    if (
        k.tonic.pitchClass != candidate.tonic_pc
        or k.mode != candidate.mode
    ):

        raise ValueError(
            "Library altered supplied tonal identity"
        )

    # Explicitly retain the experimentally verified default.
    # Secondary dominant preference can overinterpret
    # ordinary chords without progression evidence.

    rn = roman_factory(
        c,
        k,
        preferSecondaryDominants=False,
    )

    secondary = getattr(
        rn, "secondaryRomanNumeral", None
    )

    return RomanDescription(
        input_pitches=pitches,

        figure=rn.figure,
        roman_numeral=rn.romanNumeral,
        scale_degree=rn.scaleDegree,
        quality=rn.quality,
        inversion=rn.inversion(),

        input_spelling=tuple(
            p.nameWithOctave for p in c.pitches
        ),

        result_spelling=tuple(
            p.nameWithOctave for p in rn.pitches
        ),

        input_pitch_classes=tuple(sorted({
            p % 12 for p in pitches
        })),

        result_pitch_classes=tuple(sorted({
            int(p.pitchClass) for p in rn.pitches
        })),

        input_root_pc=_pitch_class(c.root()),
        result_root_pc=_pitch_class(rn.root()),

        input_bass_pc=_pitch_class(c.bass()),
        result_bass_pc=_pitch_class(rn.bass()),

        secondary_figure=(
            None if secondary is None
            else secondary.figure
        ),
    )


def analyze_harmonic_context(
    harmony: HarmonicAnalysis,
    windows: Iterable[TonalWindow],
    *,
    candidate_limit: int = 3,
) -> HarmonicContextAnalysis:
    """Describe classified harmonies under supplied tonal candidates.

    Use existing library input pitches from harmonic
    classification. Compact and Full remain distinct.

    Retain all original harmonic observations, including
    those for which no description can be produced.

    Cache successful and failed descriptions within this
    invocation only. Tonal rank and correlation do not
    enter cache identity because they do not affect the
    supplied key.
    """

    if (
        type(candidate_limit) is not int
        or candidate_limit < 1
        or candidate_limit > 24
    ):

        raise ValueError(
            "candidate_limit must be an integer from 1 to 24"
        )

    windows = tuple(windows)

    observations = []
    cache = {}

    version = None
    library = None
    library_error = None
    load_attempted = False

    requests = 0
    calls = 0
    hits = 0
    unavailable = 0

    for i, harmonic in enumerate(harmony.observations):

        if (
            harmonic.status != HarmonyStatus.CLASSIFIED
            or harmonic.interpretation is None
        ):

            observations.append(ContextualObservation(
                harmonic_index=i,
                harmonic=harmonic,
                status=ContextStatus.NOT_CLASSIFIED,
            ))

            continue

        v = harmonic.vertical

        association = associate_window(
            v.start_tick,
            v.end_tick,
            windows,
        )

        if association is None:

            observations.append(ContextualObservation(
                harmonic_index=i,
                harmonic=harmonic,
                status=ContextStatus.NO_WINDOW,
            ))

            continue

        candidates = (
            association.window.interpretation.candidates
            [:candidate_limit]
        )

        if not candidates:

            observations.append(ContextualObservation(
                harmonic_index=i,
                harmonic=harmonic,
                status=ContextStatus.NO_CANDIDATE,
                association=association,
            ))

            continue

        if not load_attempted:

            load_attempted = True

            try:

                library = _load_library()
                version = library[0]

            except Exception as exc:

                library_error = (
                    f"{type(exc).__name__}: {exc}"
                )

        pitches = harmonic.interpretation.input_pitches

        descriptions = []

        for rank, candidate in enumerate(
            candidates, start=1
        ):

            requests += 1

            if library is None:

                unavailable += 1

                descriptions.append(CandidateDescription(
                    rank=rank,
                    candidate=candidate,
                    status=DescriptionStatus.LIBRARY_UNAVAILABLE,
                    error=library_error,
                ))

                continue

            identity = (
                pitches,
                candidate.tonic,
                candidate.tonic_pc,
                candidate.mode,
            )

            if identity in cache:

                hits += 1

            else:

                calls += 1

                try:

                    description = _describe(
                        pitches,
                        candidate,
                        *library[1:],
                    )

                    cache[identity] = (
                        DescriptionStatus.DESCRIBED,
                        description,
                        None,
                    )

                except Exception as exc:

                    cache[identity] = (
                        DescriptionStatus.FAILED,
                        None,
                        f"{type(exc).__name__}: {exc}",
                    )

            status, description, error = cache[identity]

            descriptions.append(CandidateDescription(
                rank=rank,
                candidate=candidate,
                status=status,
                description=description,
                error=error,
            ))

        successes = sum(
            d.status == DescriptionStatus.DESCRIBED
            for d in descriptions
        )

        if library is None:

            status = ContextStatus.LIBRARY_UNAVAILABLE

        elif successes == len(descriptions):

            status = ContextStatus.DESCRIBED

        elif successes:

            status = ContextStatus.PARTIAL

        else:

            status = ContextStatus.FAILED

        observations.append(ContextualObservation(
            harmonic_index=i,
            harmonic=harmonic,
            status=status,
            association=association,
            descriptions=tuple(descriptions),
        ))

    return HarmonicContextAnalysis(
        harmony=harmony,
        windows=windows,
        observations=tuple(observations),
        candidate_limit=candidate_limit,
        library_version=version,
        requests=requests,
        library_calls=calls,
        cache_hits=hits,
        unavailable_requests=unavailable,
    )
