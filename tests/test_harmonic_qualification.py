"""Musically qualified chord inversions for compact reporting."""

import unittest
from types import SimpleNamespace as NS

from midi_studio.engine.theory_pipeline import (
    qualify_inversion,
    inversion_reporting_runs,
)

from midi_studio.engine.theory_report import musical_chord

from midi_studio.score.harmony import classify_verticals
from midi_studio.score.vertical import VerticalObservation


def vertical(start, end, pitches):
    pitches = tuple(sorted(pitches))

    return VerticalObservation(
        start_tick=start,
        end_tick=end,
        note_indices=tuple(range(len(pitches))),
        pitches=pitches,
        pitch_classes=tuple(sorted({
            p % 12 for p in pitches
        })),
        bass_pitch=pitches[0] if pitches else None,
        bar_1=1,
    )


class HarmonicQualificationTests(unittest.TestCase):

    def test_major_triad(self):
        for index, bass in enumerate((0, 4, 7)):
            with self.subTest(inversion=index):
                self.assertEqual(
                    qualify_inversion(
                        0, (0, 4, 7), bass, index
                    ),
                    index,
                )

    def test_minor_triad(self):
        for index, bass in enumerate((0, 3, 7)):
            self.assertEqual(
                qualify_inversion(
                    0, (0, 3, 7), bass, index
                ),
                index,
            )

    def test_diminished_triad(self):
        self.assertEqual(
            qualify_inversion(
                0, (0, 3, 6), 6, 2
            ),
            2,
        )

    def test_dominant_seventh(self):
        for index, interval in enumerate((0, 4, 7, 10)):
            self.assertEqual(
                qualify_inversion(
                    7,
                    (0, 4, 7, 10),
                    (7 + interval) % 12,
                    index,
                ),
                index,
            )

    def test_major_and_minor_sevenths(self):
        for structure in (
            (0, 4, 7, 11),
            (0, 3, 7, 10),
        ):
            for index, interval in enumerate(structure):
                self.assertEqual(
                    qualify_inversion(
                        0, structure, interval, index
                    ),
                    index,
                )

    def test_symmetrical_augmented_abstention(self):
        self.assertIsNone(
            qualify_inversion(
                0, (0, 4, 8), 4, 1
            )
        )

    def test_unrecognized_collection_abstention(self):
        self.assertIsNone(
            qualify_inversion(
                0, (0, 1, 4, 7), 4, 1
            )
        )

    def test_disagreeing_bass_and_inversion(self):
        self.assertIsNone(
            qualify_inversion(
                0, (0, 4, 7), 4, 0
            )
        )

    def test_nonchord_bass(self):
        self.assertIsNone(
            qualify_inversion(
                0, (0, 4, 7), 2, 1
            )
        )

    def test_real_music21_inversions(self):
        analysis = classify_verticals((
            vertical(0, 100, (60, 64, 67)),
            vertical(100, 200, (64, 67, 72)),
            vertical(200, 300, (55, 60, 64)),
        ))

        rows = inversion_reporting_runs(analysis)

        self.assertEqual(
            [r["inversion"] for r in rows],
            [0, 1, 2],
        )

        self.assertEqual(
            [r["bass_pc"] for r in rows],
            [0, 4, 7],
        )

    def test_same_inversion_consolidates(self):
        analysis = classify_verticals((
            vertical(0, 100, (60, 64, 67)),
            vertical(100, 200, (48, 60, 64, 67)),
        ))

        rows = inversion_reporting_runs(analysis)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["start_tick"], 0)
        self.assertEqual(rows[0]["end_tick"], 200)

    def test_silence_prevents_consolidation(self):
        analysis = classify_verticals((
            vertical(0, 100, (60, 64, 67)),
            vertical(100, 200, ()),
            vertical(200, 300, (60, 64, 67)),
        ))

        rows = inversion_reporting_runs(analysis)

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["end_tick"], 100)
        self.assertEqual(rows[1]["start_tick"], 200)

    def test_report_wording(self):
        self.assertEqual(
            musical_chord({
                "label": "C minor",
                "structure": [0, 3, 7],
                "bass_pc": 3,
                "inversion": 1,
            }),
            "C minor (first inversion, E-flat in bass)",
        )

    def test_legacy_report_compatibility(self):
        self.assertEqual(
            musical_chord({
                "label": "C major",
                "structure": [0, 4, 7],
            }),
            "C major",
        )

    def test_collection_not_given_inversion_label(self):
        self.assertEqual(
            musical_chord({
                "label": "C-root collection [C, F, G]",
                "structure": [0, 5, 7],
                "bass_pc": 5,
                "inversion": 1,
            }),
            "C-root collection [C, F, G]",
        )


if __name__ == "__main__":
    unittest.main()
