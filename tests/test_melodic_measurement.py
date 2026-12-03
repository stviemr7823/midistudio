"""Regression witnesses for qualified melodic measurement."""

import unittest
from dataclasses import FrozenInstanceError

import numpy as np

from midi_studio.models import NOTE_DTYPE

from midi_studio.engine.melodic_measurement import (
    MelodicStatus,
    measure_melodic_motion,
)


def make_notes(records):
    """Records: channel, pitch, onset, duration."""

    return np.array([
        (
            channel,
            pitch,
            80,
            start,
            duration,
            start / 960.0,
            duration / 960.0,
            start // 1920,
        )
        for channel, pitch, start, duration in records
    ], dtype=NOTE_DTYPE)


def sequence(pitches, channel=0):
    return [
        (channel, pitch, i * 480, 480)
        for i, pitch in enumerate(pitches)
    ]


class MelodicMeasurementTests(unittest.TestCase):

    def measure(self, records, **kwargs):
        return measure_melodic_motion(
            make_notes(records),
            **kwargs,
        )

    def assert_unavailable(self, result, status):
        self.assertEqual(result.status, status)
        self.assertFalse(result.available)
        self.assertIsNone(result.mean_interval)
        self.assertIsNone(result.max_interval)
        self.assertEqual(result.interval_count, 0)
        self.assertIsNone(result.repeated_fraction)
        self.assertIsNone(result.stepwise_fraction)
        self.assertIsNone(result.leap_fraction)

    def test_L01_empty(self):
        result = self.measure([])

        self.assert_unavailable(
            result,
            MelodicStatus.INSUFFICIENT,
        )

    def test_L02_single_note(self):
        result = self.measure(sequence([60]))

        self.assert_unavailable(
            result,
            MelodicStatus.INSUFFICIENT,
        )

        self.assertEqual(result.note_count, 1)

    def test_L03_repeated_pitches(self):
        result = self.measure(
            sequence([60, 60, 60, 60])
        )

        self.assertTrue(result.available)
        self.assertEqual(result.mean_interval, 0.0)
        self.assertEqual(result.max_interval, 0)
        self.assertEqual(result.interval_count, 3)
        self.assertEqual(result.repeated_count, 3)
        self.assertEqual(result.repeated_fraction, 1.0)
        self.assertEqual(result.stepwise_count, 0)
        self.assertEqual(result.leap_count, 0)

    def test_L04_stepwise_ascent(self):
        result = self.measure(
            sequence([60, 62, 64, 65, 67])
        )

        self.assertEqual(
            result.status,
            MelodicStatus.MEASURED,
        )

        self.assertEqual(result.mean_interval, 1.75)
        self.assertEqual(result.max_interval, 2)
        self.assertEqual(result.stepwise_count, 4)
        self.assertEqual(result.ascending_count, 4)
        self.assertEqual(result.descending_count, 0)

    def test_L05_stepwise_descent(self):
        result = self.measure(
            sequence([72, 70, 69, 67, 65])
        )

        self.assertEqual(result.mean_interval, 1.75)
        self.assertEqual(result.stepwise_count, 4)
        self.assertEqual(result.ascending_count, 0)
        self.assertEqual(result.descending_count, 4)

    def test_L06_mixed_motion(self):
        result = self.measure(
            sequence([60, 62, 62, 64, 72, 70])
        )

        self.assertEqual(result.interval_count, 5)
        self.assertAlmostEqual(
            result.mean_interval, 2.8
        )

        self.assertEqual(result.max_interval, 8)
        self.assertEqual(result.repeated_count, 1)
        self.assertEqual(result.stepwise_count, 3)
        self.assertEqual(result.leap_count, 1)
        self.assertEqual(result.ascending_count, 3)
        self.assertEqual(result.descending_count, 1)

        self.assertAlmostEqual(
            result.stepwise_fraction, 0.6
        )
        self.assertAlmostEqual(
            result.repeated_fraction, 0.2
        )
        self.assertAlmostEqual(
            result.leap_fraction, 0.2
        )

    def test_L07_equal_means_distinct_distribution(self):
        a = self.measure(
            sequence([60, 63, 66, 69, 72])
        )

        b = self.measure(
            sequence([60, 61, 62, 63, 72])
        )

        self.assertEqual(
            a.mean_interval, b.mean_interval
        )

        self.assertEqual(a.mean_interval, 3.0)
        self.assertEqual(a.leap_count, 4)
        self.assertEqual(b.leap_count, 1)
        self.assertEqual(b.stepwise_count, 3)

    def test_L08_simultaneous_chord(self):
        result = self.measure([
            (0, 60, 0, 480),
            (0, 64, 0, 480),
            (0, 67, 0, 480),
        ])

        self.assert_unavailable(
            result,
            MelodicStatus.POLYPHONIC,
        )

    def test_L09_nested_notes(self):
        result = self.measure([
            (0, 60, 0, 960),
            (0, 64, 240, 240),
            (0, 67, 480, 240),
        ])

        self.assert_unavailable(
            result,
            MelodicStatus.POLYPHONIC,
        )

    def test_L10_same_pitch_overlap(self):
        result = self.measure([
            (0, 60, 0, 480),
            (0, 60, 240, 480),
        ])

        self.assert_unavailable(
            result,
            MelodicStatus.POLYPHONIC,
        )

    def test_L11_one_tick_overlap(self):
        result = self.measure([
            (0, 60, 0, 481),
            (0, 62, 480, 480),
        ])

        self.assert_unavailable(
            result,
            MelodicStatus.POLYPHONIC,
        )

    def test_L12_adjacent_notes(self):
        result = self.measure([
            (0, 60, 0, 480),
            (0, 62, 480, 480),
        ])

        self.assertTrue(result.available)
        self.assertEqual(result.mean_interval, 2.0)

    def test_L13_notes_separated_by_rests(self):
        result = self.measure([
            (0, 60, 0, 240),
            (0, 65, 1920, 240),
        ])

        self.assertTrue(result.available)
        self.assertEqual(result.mean_interval, 5.0)
        self.assertEqual(result.leap_count, 1)

    def test_L14_percussion_channel(self):
        result = self.measure(
            sequence([36, 38, 42], channel=9)
        )

        self.assert_unavailable(
            result,
            MelodicStatus.PERCUSSION,
        )

    def test_L15_explicit_percussion(self):
        result = self.measure(
            sequence([36, 38, 42]),
            is_percussion=True,
        )

        self.assert_unavailable(
            result,
            MelodicStatus.PERCUSSION,
        )

    def test_L16_zero_duration_exclusion(self):
        result = self.measure([
            (0, 60, 0, 480),
            (0, 84, 240, 0),
            (0, 62, 480, 480),
        ])

        self.assertTrue(result.available)
        self.assertEqual(result.note_count, 2)

        self.assertEqual(
            result.excluded_zero_duration_count, 1
        )

        self.assertEqual(result.interval_count, 1)
        self.assertEqual(result.mean_interval, 2.0)

    def test_L17_only_zero_duration(self):
        result = self.measure([
            (0, 60, 0, 0),
            (0, 64, 480, 0),
        ])

        self.assert_unavailable(
            result,
            MelodicStatus.INSUFFICIENT,
        )

        self.assertEqual(result.note_count, 0)

        self.assertEqual(
            result.excluded_zero_duration_count, 2
        )

    def test_L18_input_order_invariance(self):
        notes = sequence([60, 62, 67, 65, 65])

        a = self.measure(notes)
        b = self.measure(list(reversed(notes)))

        self.assertEqual(a, b)

    def test_L19_signed_pitch_arithmetic(self):
        # Prevent unsigned uint8 subtraction wraparound.
        result = self.measure(sequence([127, 0]))

        self.assertEqual(result.mean_interval, 127.0)
        self.assertEqual(result.max_interval, 127)
        self.assertEqual(result.descending_count, 1)
        self.assertEqual(result.ascending_count, 0)

    def test_L20_multiple_channels_rejected(self):
        with self.assertRaises(ValueError):
            self.measure([
                (0, 60, 0, 480),
                (1, 62, 480, 480),
            ])

    def test_L21_negative_duration_rejected(self):
        with self.assertRaises(ValueError):
            self.measure([
                (0, 60, 0, -1),
            ])

    def test_L22_negative_onset_rejected(self):
        with self.assertRaises(ValueError):
            self.measure([
                (0, 60, -1, 480),
            ])

    def test_L23_input_preservation(self):
        notes = make_notes(
            sequence([60, 64, 62, 67])
        )

        before = notes.copy()

        measure_melodic_motion(notes)

        np.testing.assert_array_equal(
            notes, before
        )

    def test_L24_immutable_result(self):
        result = self.measure(sequence([60, 62]))

        with self.assertRaises(FrozenInstanceError):
            result.mean_interval = 99

    def test_L25_deterministic_interval_oracle(self):
        rng = np.random.default_rng(3403)

        for trial in range(100):
            count = int(rng.integers(2, 64))

            pitches = [
                int(p)
                for p in rng.integers(
                    0, 128, size=count
                )
            ]

            records = sequence(pitches)

            rng.shuffle(records)

            result = self.measure(records)

            signed = [
                b - a
                for a, b in zip(
                    pitches, pitches[1:]
                )
            ]

            absolute = [abs(i) for i in signed]

            with self.subTest(trial=trial):
                self.assertTrue(result.available)

                self.assertEqual(
                    result.interval_count, count - 1
                )

                self.assertAlmostEqual(
                    result.mean_interval,
                    sum(absolute) / len(absolute),
                )

                self.assertEqual(
                    result.max_interval,
                    max(absolute),
                )

                self.assertEqual(
                    result.repeated_count,
                    sum(i == 0 for i in absolute),
                )

                self.assertEqual(
                    result.stepwise_count,
                    sum(1 <= i <= 2 for i in absolute),
                )

                self.assertEqual(
                    result.leap_count,
                    sum(i >= 3 for i in absolute),
                )

                self.assertEqual(
                    result.ascending_count,
                    sum(i > 0 for i in signed),
                )

                self.assertEqual(
                    result.descending_count,
                    sum(i < 0 for i in signed),
                )

                self.assertAlmostEqual(
                    result.stepwise_fraction
                    + result.repeated_fraction
                    + result.leap_fraction,
                    1.0,
                )


if __name__ == "__main__":
    unittest.main()
