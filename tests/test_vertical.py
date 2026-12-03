"""Exact vertical evidence reconstruction tests."""

import subprocess
import sys
import unittest

import numpy as np

from midi_studio.midi.models import NOTE_DTYPE
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.score.vertical import reconstruct_verticals


def make_notes(rows):

    notes = np.zeros(len(rows), dtype=NOTE_DTYPE)

    for i, (channel, pitch, start, duration) in enumerate(rows):
        notes[i]["channel"] = channel
        notes[i]["pitch"] = pitch
        notes[i]["start_tick"] = start
        notes[i]["duration_ticks"] = duration

    return notes


def reconstruct(rows, total_ticks=1920, **kwargs):

    return reconstruct_verticals(
        make_notes(rows),
        build_measure_map(480, total_ticks),
        **kwargs,
    )


class VerticalTests(unittest.TestCase):

    def test_overlapping_notes(self):

        observations = reconstruct([
            (0, 60, 0, 1920),
            (1, 64, 0, 960),
            (2, 67, 480, 960),
            (3, 62, 960, 960),
        ])

        self.assertEqual([
            (v.start_tick, v.end_tick, v.pitches)
            for v in observations
        ], [
            (0, 480, (60, 64)),
            (480, 960, (60, 64, 67)),
            (960, 1440, (60, 62, 67)),
            (1440, 1920, (60, 62)),
        ])

    def test_doublings_and_provenance(self):

        result = reconstruct([
            (0, 60, 0, 480),
            (1, 60, 0, 480),
            (2, 72, 0, 480),
            (3, 67, 0, 480),
        ], 480)[0]

        self.assertEqual(
            result.pitches,
            (60, 60, 67, 72),
        )

        self.assertEqual(
            result.pitch_classes, (0, 7)
        )

        self.assertEqual(
            result.note_indices, (0, 1, 2, 3)
        )

        self.assertEqual(result.bass_pitch, 60)

    def test_same_pitch_rearticulation(self):

        result = reconstruct([
            (0, 60, 0, 480),
            (0, 60, 480, 480),
        ], 960)

        self.assertEqual(len(result), 2)

        self.assertEqual(
            result[0].pitches,
            result[1].pitches,
        )

        self.assertEqual(
            result[0].note_indices, (0,)
        )

        self.assertEqual(
            result[1].note_indices, (1,)
        )

    def test_explicit_silence(self):

        result = reconstruct([
            (0, 60, 480, 480),
        ])

        self.assertEqual([
            (v.start_tick, v.end_tick, v.is_silent)
            for v in result
        ], [
            (0, 480, True),
            (480, 960, False),
            (960, 1920, True),
        ])

        self.assertIsNone(result[0].bass_pitch)

    def test_empty_score(self):

        self.assertEqual(
            reconstruct([], 0), ()
        )

        result = reconstruct([], 1920)

        self.assertEqual(len(result), 1)
        self.assertTrue(result[0].is_silent)

    def test_percussion_policy(self):

        rows = [
            (0, 60, 0, 480),
            (9, 36, 0, 240),
        ]

        default = reconstruct(rows, 480)

        self.assertEqual(len(default), 1)
        self.assertEqual(default[0].pitches, (60,))

        included = reconstruct(
            rows, 480,
            include_percussion=True,
        )

        self.assertEqual(len(included), 2)

        self.assertEqual(
            included[0].pitches, (36, 60)
        )

    def test_zero_duration_note(self):

        result = reconstruct([
            (0, 60, 0, 480),
            (1, 90, 240, 0),
        ], 480)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].pitches, (60,))

    def test_measure_localization(self):

        notes = make_notes([
            (0, 60, 0, 2880),
            (1, 64, 1440, 1440),
        ])

        mapping = build_measure_map(
            480, 2880,
            [(0, 3, 4)],
        )

        result = reconstruct_verticals(notes, mapping)

        self.assertEqual(
            [v.bar_1 for v in result],
            [1, 2],
        )

    def test_sustained_note_across_measures(self):

        result = reconstruct([
            (0, 60, 0, 3840),
        ], 3840)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].bar_1, 1)
        self.assertEqual(
            result[0].duration_ticks, 3840
        )

    def test_invalid_endpoint(self):

        with self.assertRaises(ValueError):

            reconstruct([
                (0, 60, 0, 2000),
            ], 1920)

    def test_source_preservation(self):

        notes = make_notes([
            (0, 60, 0, 480),
            (1, 67, 240, 480),
        ])

        before = notes.copy()

        reconstruct_verticals(
            notes,
            build_measure_map(480, 960),
        )

        np.testing.assert_array_equal(
            before, notes
        )

    def test_brute_force_membership_parity(self):

        rng = np.random.default_rng(619)

        for trial in range(50):

            with self.subTest(trial=trial):

                rows = []

                for _ in range(40):

                    channel = int(rng.integers(0, 16))
                    pitch = int(rng.integers(36, 85))
                    start = int(rng.integers(0, 32)) * 60
                    duration = int(
                        rng.integers(0, 9)
                    ) * 60

                    rows.append((
                        channel, pitch, start, duration
                    ))

                total = 2400

                result = reconstruct(rows, total)

                eligible = [
                    (i, channel, pitch, start, duration)
                    for i, (
                        channel, pitch, start, duration
                    ) in enumerate(rows)
                    if channel != 9 and duration > 0
                ]

                boundaries = sorted(
                    {0, total}
                    | {r[3] for r in eligible}
                    | {r[3] + r[4] for r in eligible}
                )

                expected = []

                for left, right in zip(
                    boundaries, boundaries[1:]
                ):

                    active = tuple(
                        i for i, c, p, s, d in eligible
                        if s <= left < s + d
                    )

                    pitches = tuple(sorted(
                        rows[i][1] for i in active
                    ))

                    expected.append((
                        left, right, active, pitches
                    ))

                actual = [
                    (
                        v.start_tick,
                        v.end_tick,
                        v.note_indices,
                        v.pitches,
                    )
                    for v in result
                ]

                self.assertEqual(actual, expected)

    def test_headless_import(self):

        code = """
import sys
from midi_studio.score.vertical import reconstruct_verticals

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
