"""Harmonic representation and classification contracts."""

import subprocess
import sys
import unittest

from unittest.mock import patch

from midi_studio.score.vertical import VerticalObservation

from midi_studio.score.harmony import (
    HarmonyMode,
    HarmonyStatus,
    classify_verticals,
    representation_pitches,
)


def vertical(pitches, start=0):

    pitches = tuple(sorted(pitches))

    return VerticalObservation(
        start_tick=start,
        end_tick=start + 480,
        note_indices=tuple(range(len(pitches))),
        pitches=pitches,
        pitch_classes=tuple(sorted({
            p % 12 for p in pitches
        })),
        bass_pitch=pitches[0] if pitches else None,
        bar_1=1,
    )


class HarmonyTests(unittest.TestCase):

    def test_default_mode(self):

        v = vertical([60, 64, 67])

        result = classify_verticals([v])

        self.assertEqual(
            result.mode, HarmonyMode.COMPACT
        )

    def test_full_representation(self):

        v = vertical([48, 60, 64, 67, 72])

        self.assertEqual(
            representation_pitches(
                v, HarmonyMode.FULL
            ),
            v.pitches,
        )

    def test_compact_representation(self):

        v = vertical([52, 60, 67, 72, 76])

        actual = representation_pitches(
            v, HarmonyMode.COMPACT
        )

        self.assertEqual(actual, (52, 55, 60))

        self.assertEqual(
            actual[0] % 12,
            v.bass_pitch % 12,
        )

        self.assertEqual(
            tuple(sorted({p % 12 for p in actual})),
            v.pitch_classes,
        )

    def test_source_evidence_identity(self):

        v = vertical([48, 60, 64, 67])

        for mode in HarmonyMode:

            result = classify_verticals(
                [v], mode=mode
            )

            self.assertIs(
                result.observations[0].vertical,
                v,
            )

    def test_ineligible_observations(self):

        observations = [
            vertical([]),
            vertical([60, 72]),
            vertical([60, 67]),
        ]

        with patch(
            "midi_studio.score.harmony._load_library"
        ) as load:

            result = classify_verticals(
                observations
            )

            load.assert_not_called()

        self.assertEqual(
            [o.status for o in result.observations],
            [
                HarmonyStatus.SILENT,
                HarmonyStatus.SINGLE_CLASS,
                HarmonyStatus.DYAD,
            ],
        )

        self.assertEqual(result.library_calls, 0)
        self.assertIsNone(result.library_version)

    def test_conventional_triads(self):

        fixtures = [
            ([60, 64, 67], "major triad", 0),
            ([60, 63, 67], "minor triad", 0),
            ([57, 60, 63], "diminished triad", 9),
            ([64, 67, 72], "major triad", 0),
        ]

        for mode in HarmonyMode:

            for pitches, name, root in fixtures:

                with self.subTest(
                    mode=mode,
                    pitches=pitches,
                ):

                    result = classify_verticals(
                        [vertical(pitches)],
                        mode=mode,
                    )

                    observation = result.observations[0]

                    self.assertEqual(
                        observation.status,
                        HarmonyStatus.CLASSIFIED,
                    )

                    self.assertEqual(
                        observation.interpretation.common_name,
                        name,
                    )

                    self.assertEqual(
                        observation.interpretation.root_pc,
                        root,
                    )

                    self.assertTrue(
                        result.library_version
                    )

    def test_inversion(self):

        v = vertical([64, 67, 72])

        for mode in HarmonyMode:

            result = classify_verticals(
                [v], mode=mode
            )

            interpretation = (
                result.observations[0].interpretation
            )

            self.assertEqual(
                interpretation.inversion, 1
            )

            self.assertEqual(
                interpretation.bass_pc, 4
            )

    def test_cache_representation_policy(self):

        observations = [
            vertical([48, 60, 64, 67]),
            vertical([60, 64, 67], 480),
            vertical([60, 64, 67, 72], 960),
        ]

        compact = classify_verticals(
            observations,
            mode=HarmonyMode.COMPACT,
        )

        full = classify_verticals(
            observations,
            mode=HarmonyMode.FULL,
        )

        self.assertEqual(compact.library_calls, 1)
        self.assertEqual(compact.cache_hits, 2)

        self.assertEqual(full.library_calls, 3)
        self.assertEqual(full.cache_hits, 0)

        self.assertEqual(
            compact.classified_observations, 3
        )

        self.assertEqual(
            full.classified_observations, 3
        )

        self.assertIs(
            compact.observations[0].interpretation,
            compact.observations[1].interpretation,
        )

    def test_cache_lifetime(self):

        observations = [
            vertical([60, 64, 67])
        ]

        first = classify_verticals(observations)
        second = classify_verticals(observations)

        self.assertEqual(first.library_calls, 1)
        self.assertEqual(second.library_calls, 1)

        self.assertIsNot(
            first.observations[0].interpretation,
            second.observations[0].interpretation,
        )

    def test_missing_library(self):

        observations = [
            vertical([60, 64, 67]),
            vertical([60, 63, 67]),
        ]

        with patch(
            "midi_studio.score.harmony._load_library",
            side_effect=ImportError("fixture"),
        ) as load:

            result = classify_verticals(observations)

            load.assert_called_once()

        self.assertEqual(result.library_calls, 0)
        self.assertEqual(result.failed_observations, 2)

        self.assertTrue(all(
            o.status == HarmonyStatus.LIBRARY_UNAVAILABLE
            for o in result.observations
        ))

    def test_classification_failure_reuse(self):

        observations = [
            vertical([60, 64, 67]),
            vertical([60, 64, 67], 480),
        ]

        with patch(
            "midi_studio.score.harmony._classify",
            side_effect=ValueError("fixture"),
        ) as classify:

            result = classify_verticals(observations)

            classify.assert_called_once()

        self.assertEqual(result.library_calls, 1)
        self.assertEqual(result.cache_hits, 1)
        self.assertEqual(result.failed_observations, 2)

    def test_invalid_mode(self):

        with self.assertRaises(ValueError):

            classify_verticals([], mode="unknown")

    def test_empty_analysis(self):

        result = classify_verticals([])

        self.assertEqual(result.observations, ())
        self.assertEqual(result.library_calls, 0)
        self.assertIsNone(result.library_version)

    def test_lazy_headless_import(self):

        code = """
import sys
from midi_studio.score.harmony import classify_verticals

unexpected = [
    name for name in sys.modules
    if name.startswith((
        "music21",
        "PySide",
        "PyQt",
        "midi_studio.audio",
        "midi_studio.engine",
        "midi_studio.ui",
    ))
    or name == "midi_studio.models"
]

assert not unexpected, unexpected
"""

        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
        )

        self.assertEqual(
            result.returncode, 0,
            result.stdout + result.stderr,
        )


if __name__ == "__main__":
    unittest.main()
