"""Tests for polyphony span and simultaneous-onset geometry without OpenGL."""

import unittest
import numpy as np

from midi_studio.models import NOTE_DTYPE
from midi_studio.ui.polyphony_geometry import (
    extract_polyphony_spans,
    extract_simultaneous_onsets,
)


def _notes(records):
    return np.array(
        [
            (ch, pitch, 80, start, dur, start_s, dur_s, 0)
            for ch, pitch, start, dur, start_s, dur_s in records
        ],
        dtype=NOTE_DTYPE,
    )


class PolyphonyGeometryTests(unittest.TestCase):

    def test_overlapping_notes_produce_polyphony_span(self):
        arr = _notes([
            (0, 60, 0, 480, 0.0, 1.0),
            (1, 64, 240, 480, 0.5, 1.0),
        ])
        spans = extract_polyphony_spans(arr)
        self.assertEqual([(s.start_sec, s.end_sec, s.active_count) for s in spans], [
            (0.0, 0.5, 1),
            (0.5, 1.0, 2),
            (1.0, 1.5, 1),
        ])

    def test_simultaneous_onsets_detected(self):
        arr = _notes([
            (0, 60, 0, 480, 1.0, 0.5),
            (1, 64, 0, 480, 1.0, 0.5),
            (0, 67, 480, 480, 2.0, 0.5),
        ])
        markers = extract_simultaneous_onsets(arr)
        self.assertEqual(len(markers), 1)
        self.assertAlmostEqual(markers[0].time_sec, 1.0)
        self.assertEqual(markers[0].onset_count, 2)


if __name__ == "__main__":
    unittest.main()