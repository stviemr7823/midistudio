import unittest

from fractions import Fraction
from types import SimpleNamespace

import numpy as np

from midi_studio.score.vertical import VerticalObservation
from midi_studio.score.continuity import CollectionRun

from midi_studio.score.sequences import (
    SequenceKind,
    SequenceEvent,
    extract_monophonic_sequences,
    extract_vertical_sequence,
    extract_collection_sequence,
    extract_sequences,
)


def notes(*rows):

    return np.array(
        list(rows),
        dtype=[
            ("channel", "i4"),
            ("pitch", "i4"),
            ("start_tick", "i8"),
            ("duration_ticks", "i8"),
        ],
    )


def vertical(start, end, pitches=()):

    return VerticalObservation(
        start,
        end,
        tuple(range(len(pitches))),
        pitches,
        tuple(sorted({p % 12 for p in pitches})),
        min(pitches) if pitches else None,
        1,
    )


class MonophonicSequenceTests(unittest.TestCase):

    def test_empty_source(self):

        result = extract_monophonic_sequences(notes())

        self.assertEqual(result.sequences, ())
        self.assertEqual(result.channels, ())
        self.assertEqual(result.retained_note_count, 0)

    def test_single_note(self):

        result = extract_monophonic_sequences(
            notes((0, 60, 10, 8))
        )

        sequence = result.sequences[0]

        self.assertEqual(
            sequence.kind,
            SequenceKind.MONOPHONIC,
        )

        self.assertEqual(sequence.channel, 0)
        self.assertEqual(sequence.start_tick, 10)
        self.assertEqual(sequence.end_tick, 18)
        self.assertEqual(sequence.event_count, 1)

    def test_touching_notes(self):

        result = extract_monophonic_sequences(
            notes(
                (0, 60, 0, 10),
                (0, 62, 10, 10),
            )
        )

        self.assertEqual(len(result.sequences), 1)
        self.assertEqual(result.retained_note_count, 2)

    def test_rest_preserves_portion(self):

        result = extract_monophonic_sequences(
            notes(
                (0, 60, 0, 10),
                (0, 62, 1000, 10),
            )
        )

        self.assertEqual(len(result.sequences), 1)
        self.assertEqual(result.retained_note_count, 2)

    def test_simultaneous_notes_excluded(self):

        result = extract_monophonic_sequences(
            notes(
                (0, 60, 0, 10),
                (0, 64, 0, 10),
            )
        )

        self.assertEqual(result.sequences, ())

        self.assertEqual(
            result.excluded_overlapping_indices,
            (0, 1),
        )

    def test_overlap_breaks_portion(self):

        result = extract_monophonic_sequences(
            notes(
                (0, 60, 0, 10),
                (0, 62, 10, 20),
                (0, 64, 15, 5),
                (0, 65, 30, 10),
            )
        )

        self.assertEqual(len(result.sequences), 2)

        self.assertEqual(
            result.excluded_overlapping_indices,
            (1, 2),
        )

        self.assertEqual(
            result.sequences[0].events[0].source_index,
            0,
        )

        self.assertEqual(
            result.sequences[1].events[0].source_index,
            3,
        )

    def test_connected_overlap_chain(self):

        result = extract_monophonic_sequences(
            notes(
                (0, 60, 0, 10),
                (0, 62, 8, 10),
                (0, 64, 16, 10),
            )
        )

        self.assertEqual(
            result.excluded_overlapping_indices,
            (0, 1, 2),
        )

    def test_nested_overlap(self):

        result = extract_monophonic_sequences(
            notes(
                (0, 60, 0, 100),
                (0, 62, 10, 10),
                (0, 64, 30, 10),
                (0, 65, 100, 10),
            )
        )

        self.assertEqual(
            result.excluded_overlapping_indices,
            (0, 1, 2),
        )

        self.assertEqual(result.retained_note_count, 1)

    def test_channels_remain_separate(self):

        result = extract_monophonic_sequences(
            notes(
                (0, 60, 0, 10),
                (1, 64, 0, 10),
            )
        )

        self.assertEqual(len(result.sequences), 2)
        self.assertEqual(result.retained_note_count, 2)

    def test_unsorted_input_source_indices(self):

        result = extract_monophonic_sequences(
            notes(
                (0, 64, 20, 10),
                (0, 60, 0, 10),
                (0, 62, 10, 10),
            )
        )

        self.assertEqual(
            tuple(
                e.source_index
                for e in result.sequences[0].events
            ),
            (1, 2, 0),
        )

    def test_percussion_default_exclusion(self):

        result = extract_monophonic_sequences(
            notes(
                (9, 36, 0, 10),
                (0, 60, 0, 10),
            )
        )

        self.assertEqual(
            result.excluded_percussion_indices,
            (0,),
        )

        self.assertEqual(result.retained_note_count, 1)

    def test_optional_percussion(self):

        result = extract_monophonic_sequences(
            notes((9, 36, 0, 10)),
            include_percussion=True,
        )

        self.assertEqual(result.retained_note_count, 1)
        self.assertEqual(result.sequences[0].channel, 9)

    def test_zero_duration(self):

        result = extract_monophonic_sequences(
            notes(
                (0, 60, 0, 0),
                (0, 62, 0, 10),
            )
        )

        self.assertEqual(
            result.excluded_zero_duration_indices,
            (0,),
        )

        self.assertEqual(result.retained_note_count, 1)

    def test_exclusion_partition(self):

        source = notes(
            (9, 36, 0, 0),
            (0, 60, 0, 0),
            (0, 62, 0, 10),
            (0, 64, 5, 10),
            (0, 65, 15, 10),
        )

        result = extract_monophonic_sequences(source)

        indices = (
            result.excluded_percussion_indices
            + result.excluded_zero_duration_indices
            + result.excluded_overlapping_indices
            + tuple(
                e.source_index
                for s in result.sequences
                for e in s.events
            )
        )

        self.assertEqual(
            sorted(indices),
            list(range(len(source))),
        )

    def test_invalid_lifetimes(self):

        for row in (
            (0, 60, -1, 10),
            (0, 60, 0, -1),
        ):

            with self.assertRaises(ValueError):

                extract_monophonic_sequences(
                    notes(row)
                )

    def test_invalid_pitch_and_channel(self):

        for row in (
            (0, 128, 0, 10),
            (16, 60, 0, 10),
        ):

            with self.assertRaises(ValueError):

                extract_monophonic_sequences(
                    notes(row)
                )

    def test_source_unchanged(self):

        source = notes(
            (1, 60, 20, 10),
            (1, 62, 0, 10),
        )

        before = source.tobytes()

        extract_monophonic_sequences(source)

        self.assertEqual(source.tobytes(), before)

    def test_channel_inventory(self):

        result = extract_monophonic_sequences(
            notes(
                (0, 60, 0, 10),
                (0, 62, 10, 10),
                (0, 64, 15, 10),
                (0, 65, 25, 10),
                (0, 67, 35, 10),
            )
        )

        inventory = result.channels[0]

        self.assertEqual(inventory.notes, 5)
        self.assertEqual(inventory.portions, 2)
        self.assertEqual(inventory.longest_portion, 2)

        self.assertEqual(
            inventory.retained_monophonic_notes, 3
        )

        self.assertEqual(
            inventory.excluded_overlapping_notes, 2
        )


class VerticalSequenceTests(unittest.TestCase):

    def test_empty_verticals(self):

        result = extract_vertical_sequence(())

        self.assertEqual(result.event_count, 0)
        self.assertIsNone(result.start_tick)
        self.assertIsNone(result.end_tick)

    def test_bass_and_collection(self):

        result = extract_vertical_sequence(
            (
                vertical(0, 10, (48, 60, 64, 67)),
            )
        )

        event = result.events[0]

        self.assertEqual(result.kind, SequenceKind.VERTICAL)
        self.assertEqual(event.pitch, 48)
        self.assertEqual(event.pitch_classes, (0, 4, 7))
        self.assertEqual(event.bass_class, 0)

    def test_silence_retained(self):

        result = extract_vertical_sequence(
            (
                vertical(0, 10),
                vertical(10, 20, (60, 64, 67)),
                vertical(20, 30),
            )
        )

        self.assertEqual(result.event_count, 3)

        self.assertEqual(
            tuple(e.source_index for e in result.events),
            (0, 1, 2),
        )

        self.assertIsNone(result.events[0].pitch)
        self.assertEqual(result.events[0].pitch_classes, ())
        self.assertIsNone(result.events[2].bass_class)

    def test_fractional_boundaries(self):

        result = extract_vertical_sequence(
            (
                vertical(0, Fraction(5, 2)),
                vertical(Fraction(5, 2), 10),
            )
        )

        self.assertEqual(
            result.events[0].duration_ticks,
            Fraction(5, 2),
        )

    def test_discontinuous_verticals_rejected(self):

        for second_start in (5, 15):

            with self.assertRaises(ValueError):

                extract_vertical_sequence(
                    (
                        vertical(0, 10),
                        vertical(second_start, 20),
                    )
                )

    def test_invalid_interval_rejected(self):

        with self.assertRaises(ValueError):

            extract_vertical_sequence(
                (vertical(10, 10),)
            )


class CollectionSequenceTests(unittest.TestCase):

    def test_run_source_attribution(self):

        runs = (
            CollectionRun(0, 3, 0, 40, (0, 4, 7), 0),
            CollectionRun(4, 5, 40, 60, (2, 5, 7), 7),
        )

        result = extract_collection_sequence(runs)

        self.assertEqual(
            result.kind,
            SequenceKind.COLLECTION_RUN,
        )

        self.assertEqual(result.event_count, 2)
        self.assertEqual(result.events[1].source_index, 1)
        self.assertEqual(result.events[1].bass_class, 7)

    def test_no_invented_absolute_bass(self):

        result = extract_collection_sequence(
            (CollectionRun(0, 2, 0, 30, (0, 4, 7), 0),)
        )

        self.assertIsNone(result.events[0].pitch)

    def test_silent_run(self):

        result = extract_collection_sequence(
            (CollectionRun(0, 0, 0, 10, (), None),)
        )

        self.assertEqual(result.events[0].pitch_classes, ())
        self.assertIsNone(result.events[0].bass_class)

    def test_discontinuous_runs_rejected(self):

        with self.assertRaises(ValueError):

            extract_collection_sequence(
                (
                    CollectionRun(0, 0, 0, 10, (), None),
                    CollectionRun(1, 1, 20, 30, (), None),
                )
            )

    def test_combined_extraction(self):

        source = notes((0, 60, 0, 10))

        continuity = SimpleNamespace(
            verticals=(vertical(0, 10, (60,)),),
            runs=(
                CollectionRun(
                    0, 0, 0, 10, (0,), 0
                ),
            ),
        )

        result = extract_sequences(
            source,
            continuity,
        )

        self.assertEqual(len(result.sequences), 3)

        self.assertEqual(
            tuple(s.kind for s in result.sequences),
            (
                SequenceKind.MONOPHONIC,
                SequenceKind.VERTICAL,
                SequenceKind.COLLECTION_RUN,
            ),
        )

    def test_fractional_event_duration(self):

        event = SequenceEvent(
            Fraction(1, 2),
            Fraction(5, 2),
            0,
        )

        self.assertEqual(event.duration_ticks, 2)


if __name__ == "__main__":

    unittest.main()
