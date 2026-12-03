"""Regression witnesses for symbolic note activity."""

import unittest
from dataclasses import FrozenInstanceError

import numpy as np

from midi_studio.models import NOTE_DTYPE
from midi_studio.engine.note_activity import (
    NoteActivity,
    measure_note_activity,
    measure_channel_activity,
)


def make_notes(records):
    """Build an admitted-note array.

    Input records contain:
        channel, pitch, start_tick, duration_ticks
    """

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


class NoteActivityTests(unittest.TestCase):

    def measure(self, records):
        return measure_note_activity(
            make_notes(records)
        )

    def test_P01_empty_document(self):
        activity = self.measure([])

        self.assertEqual(activity, NoteActivity())
        self.assertFalse(activity.is_monophonic)

    def test_P02_single_note(self):
        activity = self.measure([
            (0, 60, 0, 480),
        ])

        self.assertEqual(activity.note_count, 1)
        self.assertEqual(activity.peak_polyphony, 1)
        self.assertEqual(activity.mean_polyphony, 1.0)
        self.assertEqual(activity.active_ticks, 480)
        self.assertEqual(activity.polyphonic_ticks, 0)
        self.assertEqual(activity.note_ticks, 480)
        self.assertTrue(activity.is_monophonic)

    def test_P03_adjacent_notes(self):
        activity = self.measure([
            (0, 60, 0, 480),
            (0, 62, 480, 480),
            (0, 64, 960, 480),
        ])

        self.assertEqual(activity.peak_polyphony, 1)
        self.assertEqual(activity.mean_polyphony, 1.0)
        self.assertEqual(activity.active_ticks, 1440)
        self.assertEqual(activity.polyphonic_ticks, 0)
        self.assertEqual(activity.onset_group_count, 3)
        self.assertEqual(
            activity.simultaneous_onset_count, 0
        )
        self.assertTrue(activity.is_monophonic)

    def test_P04_rests_excluded(self):
        activity = self.measure([
            (0, 60, 0, 240),
            (0, 64, 960, 240),
        ])

        self.assertEqual(activity.active_ticks, 480)
        self.assertEqual(activity.mean_polyphony, 1.0)
        self.assertEqual(activity.peak_polyphony, 1)

    def test_P05_single_chord(self):
        activity = self.measure([
            (0, 60, 0, 480),
            (0, 64, 0, 480),
            (0, 67, 0, 480),
        ])

        self.assertEqual(activity.peak_polyphony, 3)
        self.assertEqual(activity.mean_polyphony, 3.0)
        self.assertEqual(activity.active_ticks, 480)
        self.assertEqual(activity.polyphonic_ticks, 480)
        self.assertEqual(activity.note_ticks, 1440)
        self.assertEqual(activity.polyphonic_fraction, 1.0)
        self.assertEqual(activity.onset_group_count, 1)
        self.assertEqual(
            activity.simultaneous_onset_count, 1
        )
        self.assertFalse(activity.is_monophonic)

    def test_P06_nested_notes(self):
        activity = self.measure([
            (0, 60, 0, 960),
            (0, 64, 240, 240),
            (0, 67, 480, 240),
        ])

        self.assertEqual(activity.peak_polyphony, 2)
        self.assertEqual(activity.mean_polyphony, 1.5)
        self.assertEqual(activity.active_ticks, 960)
        self.assertEqual(activity.polyphonic_ticks, 480)
        self.assertEqual(activity.note_ticks, 1440)
        self.assertEqual(activity.polyphonic_fraction, 0.5)

    def test_P07_same_pitch_overlap(self):
        activity = self.measure([
            (0, 60, 0, 480),
            (0, 60, 240, 480),
        ])

        self.assertEqual(activity.note_count, 2)
        self.assertEqual(activity.peak_polyphony, 2)
        self.assertEqual(activity.active_ticks, 720)
        self.assertEqual(activity.polyphonic_ticks, 240)
        self.assertAlmostEqual(
            activity.mean_polyphony, 4 / 3
        )
        self.assertAlmostEqual(
            activity.polyphonic_fraction, 1 / 3
        )

    def test_P08_zero_duration_only(self):
        activity = self.measure([
            (0, 60, 480, 0),
            (0, 64, 480, 0),
        ])

        self.assertEqual(activity.note_count, 2)
        self.assertEqual(activity.zero_duration_count, 2)
        self.assertEqual(
            activity.positive_duration_count, 0
        )
        self.assertEqual(activity.peak_polyphony, 0)
        self.assertEqual(activity.mean_polyphony, 0.0)
        self.assertEqual(activity.active_ticks, 0)
        self.assertEqual(activity.polyphonic_fraction, 0.0)
        self.assertEqual(activity.onset_group_count, 1)
        self.assertEqual(
            activity.simultaneous_onset_count, 1
        )
        self.assertFalse(activity.is_monophonic)

    def test_P09_mixed_zero_duration(self):
        activity = self.measure([
            (0, 60, 0, 480),
            (0, 64, 0, 0),
            (0, 67, 240, 0),
        ])

        self.assertEqual(activity.note_count, 3)
        self.assertEqual(activity.zero_duration_count, 2)
        self.assertEqual(activity.peak_polyphony, 1)
        self.assertEqual(activity.active_ticks, 480)
        self.assertEqual(activity.polyphonic_ticks, 0)
        self.assertEqual(activity.onset_group_count, 2)
        self.assertEqual(
            activity.simultaneous_onset_count, 1
        )

    def test_P10_triple_overlap(self):
        activity = self.measure([
            (0, 60, 0, 480),
            (0, 64, 120, 480),
            (0, 67, 240, 480),
        ])

        self.assertEqual(activity.peak_polyphony, 3)
        self.assertEqual(activity.active_ticks, 720)
        self.assertEqual(activity.polyphonic_ticks, 480)
        self.assertEqual(activity.note_ticks, 1440)
        self.assertEqual(activity.mean_polyphony, 2.0)

    def test_P11_simultaneous_onset_groups(self):
        activity = self.measure([
            (0, 60, 0, 240),
            (0, 64, 0, 240),
            (0, 62, 480, 240),
            (0, 65, 960, 240),
            (0, 69, 960, 240),
            (0, 72, 960, 240),
        ])

        self.assertEqual(activity.note_count, 6)
        self.assertEqual(activity.onset_group_count, 3)
        self.assertEqual(
            activity.simultaneous_onset_count, 2
        )

    def test_P12_channel_isolation(self):
        notes = make_notes([
            (0, 60, 0, 480),
            (0, 62, 480, 480),
            (1, 64, 0, 960),
            (1, 67, 0, 960),
        ])

        channels = measure_channel_activity(notes)
        combined = measure_note_activity(notes)

        self.assertEqual(set(channels), {0, 1})

        self.assertEqual(
            channels[0].peak_polyphony, 1
        )
        self.assertEqual(
            channels[1].peak_polyphony, 2
        )
        self.assertEqual(
            combined.peak_polyphony, 3
        )
        self.assertEqual(
            combined.mean_polyphony, 3.0
        )

    def test_P13_input_order_invariance(self):
        records = [
            (0, 60, 0, 960),
            (0, 64, 240, 240),
            (0, 67, 480, 240),
        ]

        a = self.measure(records)
        b = self.measure(list(reversed(records)))

        self.assertEqual(a, b)

    def test_P14_tempo_independence(self):
        notes = make_notes([
            (0, 60, 0, 480),
            (0, 64, 240, 480),
        ])

        modified = notes.copy()

        modified["start_sec"] *= 2.0
        modified["duration_sec"] *= 2.0

        self.assertEqual(
            measure_note_activity(notes),
            measure_note_activity(modified),
        )

    def test_P15_negative_duration(self):
        with self.assertRaises(ValueError):
            self.measure([
                (0, 60, 0, -1),
            ])

    def test_P16_negative_onset(self):
        with self.assertRaises(ValueError):
            self.measure([
                (0, 60, -1, 480),
            ])

    def test_P17_input_preservation(self):
        notes = make_notes([
            (0, 67, 480, 480),
            (0, 60, 0, 960),
        ])

        before = notes.copy()

        measure_note_activity(notes)
        measure_channel_activity(notes)

        np.testing.assert_array_equal(
            before, notes
        )

    def test_P18_immutable_result(self):
        activity = self.measure([
            (0, 60, 0, 480),
        ])

        with self.assertRaises(FrozenInstanceError):
            activity.peak_polyphony = 99

    def test_P19_deterministic_sweep_oracle(self):
        # Compare the event sweep with direct,
        # tick-by-tick enumeration on small fixtures.

        rng = np.random.default_rng(3401)

        for trial in range(100):
            records = []

            for _ in range(int(rng.integers(1, 25))):
                records.append((
                    0,
                    int(rng.integers(48, 85)),
                    int(rng.integers(0, 50)),
                    int(rng.integers(0, 20)),
                ))

            activity = self.measure(records)

            limit = max(
                start + duration
                for _, _, start, duration in records
            )

            counts = [
                sum(
                    start <= tick < start + duration
                    for _, _, start, duration in records
                )
                for tick in range(limit)
            ]

            active = sum(c > 0 for c in counts)
            polyphonic = sum(c >= 2 for c in counts)
            integrated = sum(counts)
            peak = max(counts, default=0)

            with self.subTest(trial=trial):
                self.assertEqual(
                    activity.active_ticks, active
                )
                self.assertEqual(
                    activity.polyphonic_ticks,
                    polyphonic,
                )
                self.assertEqual(
                    activity.note_ticks, integrated
                )
                self.assertEqual(
                    activity.peak_polyphony, peak
                )
                self.assertAlmostEqual(
                    activity.mean_polyphony,
                    integrated / active if active else 0.0,
                )

    def test_P20_empty_channel_collection(self):
        self.assertEqual(
            measure_channel_activity(make_notes([])),
            {},
        )


if __name__ == "__main__":
    unittest.main()
