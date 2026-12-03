"""Deterministic musical continuity contracts."""

import subprocess
import sys
import unittest

from dataclasses import replace
from fractions import Fraction

import numpy as np

from midi_studio.midi.models import NOTE_DTYPE
from midi_studio.midi.measure_map import build_measure_map

from midi_studio.score.vertical import reconstruct_verticals

from midi_studio.score.continuity import (
    TransitionKind,
    RecurrenceKind,
    analyze_continuity,
    build_collection_runs,
    describe_transition,
)


def fixture(rows, total=1920):

    notes = np.zeros(
        len(rows),
        dtype=NOTE_DTYPE,
    )

    for i, (channel, pitch, start, duration) in enumerate(rows):

        notes[i]["channel"] = channel
        notes[i]["pitch"] = pitch
        notes[i]["start_tick"] = start
        notes[i]["duration_ticks"] = duration

    mapping = build_measure_map(480, total)

    verticals = reconstruct_verticals(
        notes, mapping
    )

    return notes, verticals


class ContinuityTests(unittest.TestCase):

    def test_empty_input(self):

        result = analyze_continuity(
            np.zeros(0, dtype=NOTE_DTYPE),
            [],
        )

        self.assertEqual(result.runs, ())
        self.assertEqual(result.transitions, ())
        self.assertEqual(result.recurrences, ())

    def test_exact_collection_run(self):

        notes, verticals = fixture([
            (0, 60, 0, 960),
            (1, 64, 0, 960),
            (2, 67, 0, 480),
            (2, 79, 480, 480),
        ], total=960)

        result = analyze_continuity(
            notes, verticals
        )

        self.assertEqual(len(verticals), 2)
        self.assertEqual(len(result.runs), 1)

        run = result.runs[0]

        self.assertEqual(run.observation_count, 2)
        self.assertEqual(run.duration_ticks, 960)
        self.assertEqual(run.pitch_classes, (0, 4, 7))

    def test_bass_change_separates_runs(self):

        notes, verticals = fixture([
            (0, 60, 0, 960),
            (1, 64, 0, 960),
            (2, 67, 0, 960),
            (3, 55, 240, 480),
        ], total=960)

        result = analyze_continuity(
            notes, verticals
        )

        self.assertEqual(len(result.runs), 3)

        self.assertEqual(
            [r.bass_class for r in result.runs],
            [0, 7, 0],
        )

        self.assertEqual(
            result.recurrences[0].kind,
            RecurrenceKind.BASS_ONLY,
        )

    def test_addition_transition(self):

        notes, verticals = fixture([
            (0, 60, 0, 960),
            (1, 64, 0, 960),
            (2, 67, 0, 960),
            (3, 74, 240, 480),
        ], total=960)

        result = analyze_continuity(
            notes, verticals
        )

        transition = result.transitions[0]

        self.assertEqual(
            transition.kind,
            TransitionKind.ADDITION,
        )

        self.assertEqual(
            transition.added_pitch_classes,
            (2,),
        )

        self.assertEqual(
            transition.persistent_note_indices,
            (0, 1, 2),
        )

        self.assertEqual(
            transition.pitch_class_similarity,
            Fraction(3, 4),
        )

    def test_transient_addition(self):

        notes, verticals = fixture([
            (0, 60, 0, 960),
            (1, 64, 0, 960),
            (2, 67, 0, 960),
            (3, 74, 240, 120),
        ], total=960)

        result = analyze_continuity(
            notes, verticals
        )

        recurrence = result.recurrences[0]

        self.assertEqual(
            recurrence.kind,
            RecurrenceKind.ADDITION_ONLY,
        )

        self.assertTrue(
            recurrence.all_added_classes_accounted_for
        )

        addition = recurrence.transient_additions[0]

        self.assertEqual(addition.note_index, 3)
        self.assertEqual(addition.duration_ticks, 120)

    def test_exact_articulation_gap(self):

        notes, verticals = fixture([
            (0, 60, 0, 192),
            (1, 64, 0, 192),
            (2, 67, 0, 94),
            (2, 67, 96, 96),
        ], total=192)

        result = analyze_continuity(
            notes, verticals
        )

        recurrence = result.recurrences[0]

        self.assertEqual(
            recurrence.kind,
            RecurrenceKind.REMOVAL_ONLY,
        )

        self.assertTrue(
            recurrence.all_removed_classes_matched
        )

        match = recurrence.articulation_matches[0]

        self.assertEqual(match.left_note_index, 2)
        self.assertEqual(match.right_note_index, 3)
        self.assertEqual(match.gap_ticks, 2)
        self.assertEqual(match.relative_gap, Fraction(1, 47))

    def test_articulation_with_bass_change(self):

        notes, verticals = fixture([
            (0, 60, 0, 192),
            (1, 64, 0, 192),
            (2, 55, 0, 94),
            (2, 55, 96, 96),
        ], total=192)

        recurrence = analyze_continuity(
            notes, verticals
        ).recurrences[0]

        self.assertFalse(
            recurrence.bass_class_unchanged
        )

        self.assertTrue(
            recurrence.all_removed_classes_matched
        )

    def test_channel_change_is_not_match(self):

        notes, verticals = fixture([
            (0, 60, 0, 192),
            (1, 64, 0, 192),
            (2, 67, 0, 94),
            (3, 67, 96, 96),
        ], total=192)

        recurrence = analyze_continuity(
            notes, verticals
        ).recurrences[0]

        self.assertFalse(
            recurrence.all_removed_classes_matched
        )

    def test_octave_change_is_not_match(self):

        notes, verticals = fixture([
            (0, 60, 0, 192),
            (1, 64, 0, 192),
            (2, 67, 0, 94),
            (2, 79, 96, 96),
        ], total=192)

        recurrence = analyze_continuity(
            notes, verticals
        ).recurrences[0]

        self.assertEqual(
            recurrence.articulation_matches, ()
        )

    def test_long_gap_retained(self):

        notes, verticals = fixture([
            (0, 60, 0, 960),
            (1, 64, 0, 960),
            (2, 67, 0, 120),
            (2, 67, 840, 120),
        ], total=960)

        recurrence = analyze_continuity(
            notes, verticals
        ).recurrences[0]

        self.assertTrue(
            recurrence.all_removed_classes_matched
        )

        self.assertEqual(
            recurrence.articulation_matches[0].relative_gap,
            6,
        )

    def test_silence_recurrence(self):

        notes, verticals = fixture([
            (0, 60, 0, 120),
            (0, 60, 240, 120),
        ], total=360)

        result = analyze_continuity(
            notes, verticals
        )

        recurrence = result.recurrences[0]

        self.assertEqual(
            recurrence.kind,
            RecurrenceKind.SILENCE,
        )

        self.assertEqual(
            recurrence.persistent_note_indices,
            (),
        )

        self.assertEqual(
            result.transitions[0].kind,
            TransitionKind.TO_SILENCE,
        )

        self.assertEqual(
            result.transitions[1].kind,
            TransitionKind.FROM_SILENCE,
        )

    def test_percussion_excluded(self):

        notes, verticals = fixture([
            (0, 60, 0, 480),
            (9, 38, 120, 120),
        ], total=480)

        result = analyze_continuity(
            notes, verticals
        )

        self.assertEqual(len(result.runs), 1)
        self.assertEqual(
            result.runs[0].pitch_classes,
            (0,),
        )

    def test_conservation(self):

        notes, verticals = fixture([
            (0, 60, 0, 960),
            (1, 64, 0, 480),
            (1, 64, 482, 478),
            (2, 67, 240, 480),
        ], total=960)

        result = analyze_continuity(
            notes, verticals
        )

        self.assertEqual(
            sum(r.observation_count for r in result.runs),
            len(verticals),
        )

        self.assertEqual(
            sum(r.duration_ticks for r in result.runs),
            960,
        )

        self.assertEqual(
            len(result.transitions),
            len(verticals) - 1,
        )

    def test_original_evidence_preserved(self):

        notes, verticals = fixture([
            (0, 60, 0, 480),
            (1, 64, 0, 480),
        ], total=480)

        before = notes.copy()

        result = analyze_continuity(
            notes, verticals
        )

        np.testing.assert_array_equal(
            notes, before
        )

        for original, retained in zip(
            verticals, result.verticals
        ):

            self.assertIs(original, retained)

    def test_noncontiguous_chronology_rejected(self):

        notes, verticals = fixture([
            (0, 60, 0, 480),
            (1, 64, 480, 480),
        ], total=960)

        bad = (
            verticals[0],
            replace(
                verticals[1],
                start_tick=481,
            ),
        )

        with self.assertRaises(ValueError):
            build_collection_runs(bad)

    def test_invalid_note_reference_rejected(self):

        notes, verticals = fixture([
            (0, 60, 0, 480),
        ], total=480)

        bad = (
            replace(
                verticals[0],
                note_indices=(100,),
            ),
        )

        with self.assertRaises(ValueError):
            analyze_continuity(notes, bad)

    def test_headless_import(self):

        code = """
import sys

from midi_studio.score.continuity import analyze_continuity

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
