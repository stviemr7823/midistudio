import unittest

from fractions import Fraction
from unittest.mock import patch
from dataclasses import replace

from midi_studio.score.vertical import (
    VerticalObservation,
)

from midi_studio.score.harmony import (
    HarmonyMode,
    HarmonyStatus,
    HarmonicAnalysis,
    HarmonicObservation,
    HarmonicInterpretation,
)

from midi_studio.score.tonality import (
    TonalCandidate,
    TonalEvidence,
    TonalInterpretation,
    TonalStatus,
    TonalWeighting,
    TonalWindow,
)

from midi_studio.score.harmonic_context import (
    ContextStatus,
    DescriptionStatus,
    RomanDescription,
    associate_window,
    analyze_harmonic_context,
)


def candidate(tonic="C", pc=0, mode="major", score=.9):

    return TonalCandidate(
        tonic, pc, mode, score
    )


def window(start=0, end=100, candidates=None):

    if candidates is None:
        candidates = (candidate(),)

    evidence = TonalEvidence(
        Fraction(start),
        Fraction(end),
        TonalWeighting.VERTICAL_DURATION,
        tuple(Fraction(1) for _ in range(12)),
    )

    return TonalWindow(
        1, 8,
        TonalInterpretation(
            evidence,
            (
                TonalStatus.INTERPRETED
                if candidates
                else TonalStatus.NO_PITCHED_EVIDENCE
            ),
            tuple(candidates),
        ),
    )


def observation(
    start=10,
    end=20,
    pitches=(60, 64, 67),
    status=HarmonyStatus.CLASSIFIED,
):

    v = VerticalObservation(
        start,
        end,
        tuple(range(len(pitches))),
        pitches,
        tuple(sorted({p % 12 for p in pitches})),
        min(pitches) if pitches else None,
        1,
    )

    interpretation = None

    if status == HarmonyStatus.CLASSIFIED:

        interpretation = HarmonicInterpretation(
            input_pitches=pitches,
            common_name="major triad",
            quality="major",
            root_pc=0,
            bass_pc=min(pitches) % 12,
            inversion=0,
            forte_class="3-11",
        )

    return HarmonicObservation(
        v,
        status,
        interpretation,
    )


def harmony(*observations, mode=HarmonyMode.COMPACT):

    return HarmonicAnalysis(
        mode=mode,
        library_version=None,
        observations=observations,
        eligible_observations=len(observations),
        library_calls=0,
        cache_hits=0,
    )


class WindowAssociationTests(unittest.TestCase):

    def setUp(self):

        self.windows = (
            window(0, 80),
            window(10, 90),
            window(20, 100),
        )

    def test_first_boundary(self):

        a = associate_window(0, 5, self.windows)

        self.assertEqual(a.window_index, 0)
        self.assertEqual(a.overlap_ticks, 5)

    def test_nearest_center(self):

        a = associate_window(45, 55, self.windows)

        self.assertEqual(a.window_index, 1)

    def test_earliest_start_tiebreak(self):

        a = associate_window(44, 46, self.windows)

        self.assertEqual(a.window_index, 0)

    def test_original_index_tiebreak(self):

        a = associate_window(
            10, 20, (window(), window())
        )

        self.assertEqual(a.window_index, 0)

    def test_last_boundary(self):

        a = associate_window(95, 100, self.windows)

        self.assertEqual(a.window_index, 2)

    def test_no_positive_overlap(self):

        self.assertIsNone(
            associate_window(100, 110, self.windows)
        )

    def test_zero_duration(self):

        self.assertIsNone(
            associate_window(80, 80, self.windows)
        )

    def test_fractional_overlap(self):

        a = associate_window(
            Fraction(199, 2),
            Fraction(201, 2),
            self.windows,
        )

        self.assertEqual(a.window_index, 2)
        self.assertEqual(a.overlap_ticks, Fraction(1, 2))

    def test_overlap_precedes_center(self):

        a = associate_window(
            30, 70,
            (window(0, 100), window(40, 60)),
        )

        self.assertEqual(a.window_index, 0)

    def test_candidate_independence(self):

        windows = (
            window(0, 80, ()),
            window(10, 90),
        )

        a = associate_window(0, 5, windows)

        self.assertEqual(a.window_index, 0)

    def test_invalid_intervals(self):

        for start, end in ((-1, 10), (20, 10)):

            with self.assertRaises(ValueError):

                associate_window(
                    start, end, self.windows
                )


class ContextAccountingTests(unittest.TestCase):

    def test_invalid_candidate_limits(self):

        for limit in (0, -1, 25, 1.5, True, "3"):

            with self.assertRaises(ValueError):

                analyze_harmonic_context(
                    harmony(), (),
                    candidate_limit=limit,
                )

    def test_empty_analysis_is_lazy(self):

        with patch(
            "midi_studio.score.harmonic_context._load_library"
        ) as loader:

            result = analyze_harmonic_context(
                harmony(), ()
            )

        loader.assert_not_called()

        self.assertEqual(result.observations, ())
        self.assertEqual(result.requests, 0)

    def test_nonclassified_preservation(self):

        observations = tuple(
            observation(status=status)
            for status in HarmonyStatus
            if status != HarmonyStatus.CLASSIFIED
        )

        h = harmony(*observations)

        with patch(
            "midi_studio.score.harmonic_context._load_library"
        ) as loader:

            result = analyze_harmonic_context(
                h, (window(),)
            )

        loader.assert_not_called()

        self.assertIs(result.harmony, h)

        for i, record in enumerate(result.observations):

            self.assertEqual(record.harmonic_index, i)

            self.assertIs(
                record.harmonic,
                observations[i],
            )

            self.assertEqual(
                record.status,
                ContextStatus.NOT_CLASSIFIED,
            )

    def test_no_window(self):

        result = analyze_harmonic_context(
            harmony(observation()), ()
        )

        self.assertEqual(
            result.observations[0].status,
            ContextStatus.NO_WINDOW,
        )

    def test_no_candidate(self):

        result = analyze_harmonic_context(
            harmony(observation()),
            (window(candidates=()),),
        )

        self.assertEqual(
            result.observations[0].status,
            ContextStatus.NO_CANDIDATE,
        )

    def test_unavailable_library(self):

        h = harmony(
            observation(),
            observation(20, 30),
        )

        with patch(
            "midi_studio.score.harmonic_context._load_library",
            side_effect=ImportError("fixture"),
        ) as loader:

            result = analyze_harmonic_context(
                h, (window(),)
            )

        loader.assert_called_once()

        self.assertEqual(result.requests, 2)
        self.assertEqual(result.unavailable_requests, 2)
        self.assertEqual(result.library_calls, 0)

        for record in result.observations:

            self.assertEqual(
                record.status,
                ContextStatus.LIBRARY_UNAVAILABLE,
            )

            self.assertEqual(
                record.descriptions[0].status,
                DescriptionStatus.LIBRARY_UNAVAILABLE,
            )

    def test_failed_results_are_cached(self):

        h = harmony(
            observation(),
            observation(20, 30),
        )

        with (
            patch(
                "midi_studio.score.harmonic_context._load_library",
                return_value=("test", None, None, None),
            ),
            patch(
                "midi_studio.score.harmonic_context._describe",
                side_effect=ValueError("fixture"),
            ) as describe,
        ):

            result = analyze_harmonic_context(
                h, (window(),)
            )

        describe.assert_called_once()

        self.assertEqual(result.requests, 2)
        self.assertEqual(result.library_calls, 1)
        self.assertEqual(result.cache_hits, 1)
        self.assertEqual(result.failed_descriptions, 2)

    def test_partial_failure(self):

        candidates = (
            candidate(),
            candidate("A", 9, "minor"),
        )

        with (
            patch(
                "midi_studio.score.harmonic_context._load_library",
                return_value=("test", None, None, None),
            ),
            patch(
                "midi_studio.score.harmonic_context._describe",
                side_effect=(
                    object(),
                    ValueError("fixture"),
                ),
            ),
        ):

            result = analyze_harmonic_context(
                harmony(observation()),
                (window(candidates=candidates),),
            )

        self.assertEqual(
            result.observations[0].status,
            ContextStatus.PARTIAL,
        )

        self.assertEqual(result.successful_descriptions, 1)
        self.assertEqual(result.failed_descriptions, 1)

    def test_spelling_in_cache_identity(self):

        candidates = (
            candidate("C#", 1),
            candidate("D-", 1),
        )

        with (
            patch(
                "midi_studio.score.harmonic_context._load_library",
                return_value=("test", None, None, None),
            ),
            patch(
                "midi_studio.score.harmonic_context._describe",
                return_value=object(),
            ),
        ):

            result = analyze_harmonic_context(
                harmony(observation()),
                (window(candidates=candidates),),
            )

        self.assertEqual(result.library_calls, 2)

    def test_correlation_not_in_cache_identity(self):

        windows = (
            window(0, 40, (candidate(score=.9),)),
            window(40, 80, (candidate(score=.7),)),
        )

        h = harmony(
            observation(10, 20),
            observation(50, 60),
        )

        with (
            patch(
                "midi_studio.score.harmonic_context._load_library",
                return_value=("test", None, None, None),
            ),
            patch(
                "midi_studio.score.harmonic_context._describe",
                return_value=object(),
            ),
        ):

            result = analyze_harmonic_context(
                h, windows
            )

        self.assertEqual(result.library_calls, 1)
        self.assertEqual(result.cache_hits, 1)

        self.assertEqual(
            result.observations[1]
            .descriptions[0].candidate.correlation,
            .7,
        )


try:

    import music21

except ImportError:

    music21 = None


@unittest.skipIf(
    music21 is None,
    "Optional music21 equipment unavailable",
)
class Music21ContextTests(unittest.TestCase):

    def test_competing_contexts(self):

        candidates = (
            candidate(),
            candidate("A", 9, "minor"),
            candidate("F", 5),
        )

        o = observation()
        w = window(candidates=candidates)

        result = analyze_harmonic_context(
            harmony(o), (w,)
        )

        record = result.observations[0]

        self.assertIs(record.harmonic, o)
        self.assertIs(record.association.window, w)

        self.assertEqual(
            tuple(
                d.description.figure
                for d in record.descriptions
            ),
            ("I", "III", "V"),
        )

    def test_candidate_limit(self):

        candidates = (
            candidate(),
            candidate("A", 9, "minor"),
            candidate("F", 5),
        )

        result = analyze_harmonic_context(
            harmony(observation()),
            (window(candidates=candidates),),
            candidate_limit=2,
        )

        self.assertEqual(result.requests, 2)

        self.assertEqual(
            tuple(
                d.rank
                for d in result.observations[0].descriptions
            ),
            (1, 2),
        )

    def test_fewer_than_requested_candidates(self):

        result = analyze_harmonic_context(
            harmony(observation()),
            (window(),),
            candidate_limit=3,
        )

        self.assertEqual(result.requests, 1)

    def test_full_representation_retained(self):

        pitches = (48, 60, 64, 67, 72, 76)

        h = harmony(
            observation(pitches=pitches),
            mode=HarmonyMode.FULL,
        )

        result = analyze_harmonic_context(
            h, (window(),)
        )

        d = result.observations[0].descriptions[0].description

        self.assertEqual(d.input_pitches, pitches)
        self.assertEqual(d.figure, "I")
        self.assertTrue(d.pitch_class_parity)
        self.assertTrue(d.root_parity)
        self.assertTrue(d.bass_parity)

    def test_first_inversion(self):

        result = analyze_harmonic_context(
            harmony(observation(pitches=(52, 55, 60))),
            (window(),),
        )

        d = result.observations[0].descriptions[0].description

        self.assertEqual(d.figure, "I6")
        self.assertEqual(d.inversion, 1)

    def test_cache_scope(self):

        h = harmony(
            observation(),
            observation(20, 30),
        )

        first = analyze_harmonic_context(
            h, (window(),)
        )

        second = analyze_harmonic_context(
            h, (window(),)
        )

        for result in (first, second):

            self.assertEqual(result.library_calls, 1)
            self.assertEqual(result.cache_hits, 1)
            self.assertEqual(result.requests, 2)

        self.assertIs(
            first.observations[0].descriptions[0].description,
            first.observations[1].descriptions[0].description,
        )

        self.assertIsNot(
            first.observations[0].descriptions[0].description,
            second.observations[0].descriptions[0].description,
        )

    def test_secondary_preference_disabled(self):

        result = analyze_harmonic_context(
            harmony(observation()),
            (window(),),
        )

        d = result.observations[0].descriptions[0].description

        self.assertEqual(d.figure, "I")
        self.assertIsNone(d.secondary_figure)


if __name__ == "__main__":

    unittest.main()
