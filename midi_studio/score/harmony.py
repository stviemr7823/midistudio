"""Harmonic interpretations of exact vertical MIDI evidence.

Music21 interpretations are provisional descriptive
observations, not established harmonic functions.

Original vertical evidence is retained in both analysis
modes. Music21 is loaded only when classification is needed.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Iterable

from midi_studio.score.vertical import VerticalObservation


class HarmonyMode(StrEnum):

    COMPACT = "compact"
    FULL = "full"


class HarmonyStatus(StrEnum):

    SILENT = "silent"
    SINGLE_CLASS = "single_class"
    DYAD = "dyad"
    CLASSIFIED = "classified"
    LIBRARY_UNAVAILABLE = "library_unavailable"
    CLASSIFICATION_FAILED = "classification_failed"


@dataclass(frozen=True, slots=True)
class HarmonicInterpretation:

    input_pitches: tuple[int, ...]
    common_name: str
    quality: str
    root_pc: int | None
    bass_pc: int | None
    inversion: int
    forte_class: str


@dataclass(frozen=True, slots=True)
class HarmonicObservation:

    vertical: VerticalObservation
    status: HarmonyStatus
    interpretation: HarmonicInterpretation | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class HarmonicAnalysis:

    mode: HarmonyMode
    library_version: str | None

    observations: tuple[HarmonicObservation, ...]

    eligible_observations: int
    library_calls: int
    cache_hits: int

    @property
    def classified_observations(self) -> int:

        return sum(
            o.status == HarmonyStatus.CLASSIFIED
            for o in self.observations
        )

    @property
    def failed_observations(self) -> int:

        return sum(
            o.status in {
                HarmonyStatus.LIBRARY_UNAVAILABLE,
                HarmonyStatus.CLASSIFICATION_FAILED,
            }
            for o in self.observations
        )


def representation_pitches(
    vertical: VerticalObservation,
    mode: HarmonyMode = HarmonyMode.COMPACT,
) -> tuple[int, ...]:
    """Prepare library input without modifying source evidence."""

    mode = HarmonyMode(mode)

    if mode == HarmonyMode.FULL:
        return vertical.pitches

    if vertical.bass_pitch is None:
        return ()

    bass = vertical.bass_pitch % 12
    lowest = 48 + bass

    return tuple(sorted(
        lowest + ((pc - bass) % 12)
        for pc in vertical.pitch_classes
    ))


def _load_library():
    """Keep the optional analytical dependency lazy."""

    import music21
    from music21 import chord

    return music21.__version__, chord.Chord


def _classify(
    pitches: tuple[int, ...],
    chord_factory,
) -> HarmonicInterpretation:

    c = chord_factory(list(pitches))

    recovered = tuple(sorted(
        int(p.midi) for p in c.pitches
    ))

    if recovered != pitches:
        raise ValueError(
            "Library altered the supplied MIDI pitches"
        )

    root = c.root()
    bass = c.bass()

    return HarmonicInterpretation(
        input_pitches=pitches,
        common_name=c.commonName,
        quality=c.quality,
        root_pc=(
            int(root.pitchClass)
            if root is not None else None
        ),
        bass_pc=(
            int(bass.pitchClass)
            if bass is not None else None
        ),
        inversion=c.inversion(),
        forte_class=c.forteClass,
    )


def classify_verticals(
    verticals: Iterable[VerticalObservation],
    *,
    mode: HarmonyMode = HarmonyMode.COMPACT,
    chord_cache=None,
) -> HarmonicAnalysis:
    """Classify eligible verticals using the selected mode.

    Three distinct pitch classes are required for initial
    chord classification.

    Silence, single pitch classes and dyads remain explicit
    observations. No chord label is imposed on them.

    Classifications are reused within this analysis only.
    Failed classifications are also cached to avoid repeating
    a known failure.

    Original vertical observations are retained by reference.
    """

    mode = HarmonyMode(mode)

    observations: list[HarmonicObservation] = []

    cache: dict[
        tuple[int, ...],
        tuple[
            HarmonicInterpretation | None,
            str | None,
        ],
    ] = {}

    version = None
    chord_factory = None

    load_attempted = False
    load_error = None

    eligible = 0
    calls = 0
    hits = 0

    for vertical in verticals:

        cardinality = len(vertical.pitch_classes)

        if cardinality == 0:

            observations.append(HarmonicObservation(
                vertical,
                HarmonyStatus.SILENT,
            ))

            continue

        if cardinality == 1:

            observations.append(HarmonicObservation(
                vertical,
                HarmonyStatus.SINGLE_CLASS,
            ))

            continue

        if cardinality == 2:

            observations.append(HarmonicObservation(
                vertical,
                HarmonyStatus.DYAD,
            ))

            continue

        eligible += 1

        if not load_attempted:

            load_attempted = True

            try:
                version, chord_factory = _load_library()

            except ImportError as exc:
                load_error = str(exc)

        if chord_factory is None:

            observations.append(HarmonicObservation(
                vertical,
                HarmonyStatus.LIBRARY_UNAVAILABLE,
                error=load_error,
            ))

            continue

        pitches = representation_pitches(
            vertical, mode
        )

        if pitches in cache:

            hits += 1

        else:

            calls += 1

            try:

                interpretation = _classify(
                    pitches, chord_factory if chord_cache is None else chord_cache.factory(chord_factory)
                )

                cache[pitches] = (
                    interpretation, None
                )

            except Exception as exc:

                if chord_cache is not None:
                    chord_cache.discard(pitches)
                cache[pitches] = (
                    None,
                    f"{type(exc).__name__}: {exc}",
                )

        interpretation, error = cache[pitches]

        status = (
            HarmonyStatus.CLASSIFIED
            if interpretation is not None
            else HarmonyStatus.CLASSIFICATION_FAILED
        )

        observations.append(HarmonicObservation(
            vertical=vertical,
            status=status,
            interpretation=interpretation,
            error=error,
        ))

    return HarmonicAnalysis(
        mode=mode,
        library_version=version,
        observations=tuple(observations),
        eligible_observations=eligible,
        library_calls=calls,
        cache_hits=hits,
    )
