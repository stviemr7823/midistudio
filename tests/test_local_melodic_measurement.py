"""Regression witnesses for local melodic qualification."""

import unittest

import numpy as np

from midi_studio.models import NOTE_DTYPE

from midi_studio.engine.melodic_measurement import (
    MelodicStatus,
    measure_melodic_motion,
)


def make_notes(records, channel=0):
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
        for pitch, start, duration in records
    ], dtype=NOTE_DTYPE)


def sequence(pitches, start=0):
    return [
        (pitch, start + i * 480, 480)
        for i, pitch in enumerate(pitches)
    ]


class LocalMelodicTests(unittest.TestCase):

    def measure(self, records, channel=0):
        return measure_melodic_motion(
            make_notes(records, channel)
        )

    def test_Q01_empty(self):
        result = self.measure([])

        self.assertEqual(
            result.status,
            MelodicStatus.INSUFFICIENT,
        )

        self.assertIsNone(result.note_coverage)
        self.assertIsNone(result.transition_coverage)

    def test_Q02_single_note(self):
        result = self.measure([(60, 0, 480)])

        self.assertEqual(
            result.status,
            MelodicStatus.INSUFFICIENT,
        )

        self.assertEqual(result.note_coverage, 0.0)
        self.assertIsNone(result.transition_coverage)
        self.assertEqual(result.onset_group_count, 1)

    def test_Q03_complete_sequence(self):
        result = self.measure(
            sequence([60, 62, 64, 65])
        )

        self.assertEqual(
            result.status,
            MelodicStatus.MEASURED,
        )

        self.assertTrue(result.available)
        self.assertEqual(result.interval_count, 3)
        self.assertEqual(result.note_coverage, 1.0)
        self.assertEqual(result.transition_coverage, 1.0)
        self.assertEqual(result.qualified_run_count, 1)
        self.assertEqual(result.longest_run_notes, 4)
        self.assertEqual(result.overlapping_note_count, 0)

    def test_Q04_single_chord(self):
        result = self.measure([
            (60, 0, 480),
            (64, 0, 480),
            (67, 0, 480),
        ])

        self.assertEqual(
            result.status,
            MelodicStatus.POLYPHONIC,
        )

        self.assertFalse(result.available)
        self.assertEqual(result.overlapping_note_count, 3)
        self.assertEqual(result.onset_group_count, 1)
        self.assertEqual(result.candidate_transition_count, 0)
        self.assertIsNone(result.transition_coverage)
        self.assertIsNone(result.mean_interval)

    def test_Q05_melody_before_chord(self):
        result = self.measure(
            sequence([60, 62, 64])
            + [
                (65, 1440, 480),
                (69, 1440, 480),
            ]
        )

        self.assertEqual(
            result.status,
            MelodicStatus.PARTIAL,
        )

        self.assertTrue(result.available)
        self.assertEqual(result.interval_count, 2)
        self.assertEqual(result.participating_note_count, 3)
        self.assertEqual(result.overlapping_note_count, 2)
        self.assertEqual(result.candidate_transition_count, 3)
        self.assertEqual(result.note_coverage, 0.6)
        self.assertAlmostEqual(
            result.transition_coverage, 2 / 3
        )

        self.assertEqual(result.mean_interval, 2.0)

    def test_Q06_melody_after_chord(self):
        result = self.measure([
            (60, 0, 480),
            (64, 0, 480),
        ] + sequence(
            [65, 67, 69], start=480
        ))

        self.assertEqual(
            result.status,
            MelodicStatus.PARTIAL,
        )

        self.assertEqual(result.interval_count, 2)
        self.assertEqual(result.participating_note_count, 3)
        self.assertEqual(result.qualified_run_count, 1)

    def test_Q07_separated_runs(self):
        result = self.measure(
            sequence([60, 62, 64])
            + [
                (65, 1440, 480),
                (69, 1440, 480),
            ]
            + sequence(
                [72, 71, 69], start=1920
            )
        )

        self.assertEqual(
            result.status,
            MelodicStatus.PARTIAL,
        )

        self.assertEqual(result.interval_count, 4)
        self.assertEqual(result.participating_note_count, 6)
        self.assertEqual(result.qualified_run_count, 2)
        self.assertEqual(result.longest_run_notes, 3)
        self.assertEqual(result.ascending_count, 2)
        self.assertEqual(result.descending_count, 2)
        self.assertEqual(result.stepwise_count, 4)
        self.assertEqual(result.mean_interval, 1.75)

    def test_Q08_no_fabricated_bridge(self):
        result = self.measure([
            (60, 0, 480),
            (64, 480, 480),
            (67, 480, 480),
            (72, 960, 480),
        ])

        self.assertEqual(
            result.status,
            MelodicStatus.POLYPHONIC,
        )

        self.assertEqual(result.interval_count, 0)
        self.assertEqual(result.participating_note_count, 0)
        self.assertEqual(result.transition_coverage, 0.0)

    def test_Q09_nested_overlap(self):
        result = self.measure([
            (60, 0, 1920),
            (64, 480, 240),
            (67, 960, 240),
        ])

        self.assertEqual(result.overlapping_note_count, 3)
        self.assertFalse(result.available)

    def test_Q10_recovery_after_small_overlap(self):
        result = self.measure([
            (60, 0, 481),
            (62, 480, 480),
            (64, 960, 480),
            (65, 1440, 480),
        ])

        self.assertEqual(
            result.status,
            MelodicStatus.PARTIAL,
        )

        self.assertEqual(result.overlapping_note_count, 2)
        self.assertEqual(result.interval_count, 1)
        self.assertEqual(result.participating_note_count, 2)
        self.assertEqual(result.mean_interval, 1.0)
        self.assertEqual(result.longest_run_notes, 2)

    def test_Q11_same_pitch_overlap(self):
        result = self.measure([
            (60, 0, 480),
            (60, 240, 480),
        ])

        self.assertEqual(result.overlapping_note_count, 2)
        self.assertFalse(result.available)

    def test_Q12_repeated_pitch_sequence(self):
        result = self.measure(
            sequence([60, 60, 60])
        )

        self.assertEqual(result.mean_interval, 0.0)
        self.assertEqual(result.repeated_count, 2)
        self.assertEqual(result.note_coverage, 1.0)

    def test_Q13_zero_duration_exclusion(self):
        result = self.measure([
            (60, 0, 480),
            (84, 240, 0),
            (62, 480, 480),
        ])

        self.assertEqual(
            result.status,
            MelodicStatus.MEASURED,
        )

        self.assertEqual(result.note_count, 2)
        self.assertEqual(
            result.excluded_zero_duration_count, 1
        )
        self.assertEqual(result.mean_interval, 2.0)

    def test_Q14_rest_preserved(self):
        result = self.measure([
            (60, 0, 240),
            (65, 1920, 240),
        ])

        self.assertEqual(
            result.status,
            MelodicStatus.MEASURED,
        )

        self.assertEqual(result.interval_count, 1)
        self.assertEqual(result.mean_interval, 5.0)

    def test_Q15_unsorted_input(self):
        records = sequence([72, 70, 67, 65])

        self.assertEqual(
            self.measure(records),
            self.measure(list(reversed(records))),
        )

    def test_Q16_isolated_note(self):
        result = self.measure([
            (60, 0, 480),
            (62, 0, 480),
            (64, 480, 480),
            (65, 960, 480),
            (69, 960, 480),
        ])

        self.assertEqual(result.overlapping_note_count, 4)
        self.assertEqual(result.participating_note_count, 0)
        self.assertEqual(result.qualified_run_count, 0)

    def test_Q17_percussion_coverage_not_applicable(self):
        result = self.measure(
            sequence([36, 38, 42]),
            channel=9,
        )

        self.assertEqual(
            result.status,
            MelodicStatus.PERCUSSION,
        )

        self.assertIsNone(result.note_coverage)
        self.assertIsNone(result.transition_coverage)
        self.assertFalse(result.available)

    def test_Q18_partial_repeated_pitch(self):
        result = self.measure(
            sequence([60, 60, 60])
            + [
                (64, 1440, 480),
                (67, 1440, 480),
            ]
        )

        self.assertEqual(
            result.status,
            MelodicStatus.PARTIAL,
        )

        self.assertEqual(result.mean_interval, 0.0)
        self.assertEqual(result.repeated_fraction, 1.0)
        self.assertEqual(result.interval_count, 2)

    def test_Q19_input_preservation(self):
        notes = make_notes(
            sequence([60, 62, 64])
            + [
                (65, 1440, 480),
                (69, 1440, 480),
            ]
        )

        before = notes.copy()

        measure_melodic_motion(notes)

        np.testing.assert_array_equal(
            notes, before
        )

    def test_Q20_randomized_reference_oracle(self):
        """Independent pairwise overlap and transition oracle."""

        rng = np.random.default_rng(34062)

        for trial in range(300):
            records = [
                (
                    int(rng.integers(0, 128)),
                    int(rng.integers(0, 150)),
                    int(rng.integers(0, 20)),
                )
                for _ in range(
                    int(rng.integers(1, 60))
                )
            ]

            result = self.measure(records)

            positive = sorted(
                [
                    record for record in records
                    if record[2] > 0
                ],
                key=lambda record: record[1],
            )

            overlap = [
                any(
                    i != j
                    and start < other_start + other_duration
                    and other_start < start + duration
                    for j, (
                        _, other_start, other_duration
                    ) in enumerate(positive)
                )
                for i, (_, start, duration)
                in enumerate(positive)
            ]

            onsets = sorted({
                start for _, start, _ in positive
            })

            groups = [
                [
                    i for i, (_, start, _)
                    in enumerate(positive)
                    if start == onset
                ]
                for onset in onsets
            ]

            expected = []
            participating = set()
            accepted_edges = []

            for edge, (left, right) in enumerate(
                zip(groups, groups[1:])
            ):
                if len(left) != 1 or len(right) != 1:
                    continue

                a, b = left[0], right[0]

                if overlap[a] or overlap[b]:
                    continue

                expected.append(
                    positive[b][0] - positive[a][0]
                )

                accepted_edges.append(edge)
                participating.update((a, b))

            runs = sum(
                i == 0
                or edge != accepted_edges[i - 1] + 1
                for i, edge in enumerate(accepted_edges)
            )

            with self.subTest(trial=trial):
                self.assertEqual(
                    result.overlapping_note_count,
                    sum(overlap),
                )

                self.assertEqual(
                    result.interval_count,
                    len(expected),
                )

                self.assertEqual(
                    result.participating_note_count,
                    len(participating),
                )

                self.assertEqual(
                    result.candidate_transition_count,
                    max(0, len(onsets) - 1),
                )

                self.assertEqual(
                    result.qualified_run_count,
                    runs,
                )

                if expected:
                    absolute = [
                        abs(i) for i in expected
                    ]

                    self.assertTrue(result.available)

                    self.assertAlmostEqual(
                        result.mean_interval,
                        sum(absolute) / len(absolute),
                    )

                    self.assertEqual(
                        result.max_interval,
                        max(absolute),
                    )

                    self.assertEqual(
                        result.ascending_count,
                        sum(i > 0 for i in expected),
                    )

                    self.assertEqual(
                        result.descending_count,
                        sum(i < 0 for i in expected),
                    )

                    self.assertEqual(
                        result.repeated_count,
                        sum(i == 0 for i in expected),
                    )

                else:
                    self.assertFalse(result.available)
                    self.assertIsNone(result.mean_interval)


if __name__ == "__main__":
    unittest.main()
