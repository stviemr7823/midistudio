"""Tests for melodic qualification connector geometry without OpenGL."""

import unittest
import numpy as np

from midi_studio.models import NOTE_DTYPE
from midi_studio.ui.melodic_geometry import (
    extract_qualified_segments,
    visible_segments,
)


def _notes(records, channel=0):
    return np.array(
        [
            (channel, pitch, 80, start, dur, start / 960.0, dur / 960.0, start // 1920)
            for pitch, start, dur in records
        ],
        dtype=NOTE_DTYPE,
    )


class MelodicGeometryTests(unittest.TestCase):

    def test_monophonic_run_produces_segments(self):
        arr = _notes([(60, 0, 480), (62, 480, 480), (65, 960, 480)])
        segs = extract_qualified_segments(arr)
        self.assertEqual(len(segs), 2)
        self.assertEqual(segs[0].semitone_delta, 2)
        self.assertEqual(segs[1].semitone_delta, 3)

    def test_abstains_on_chord_and_percussion(self):
        chord = _notes([(60, 0, 480), (64, 0, 480), (67, 480, 480)])
        self.assertEqual(extract_qualified_segments(chord), [])

        perc = _notes([(36, 0, 120), (38, 480, 120)], channel=9)
        self.assertEqual(extract_qualified_segments(perc, is_percussion=True), [])

    def test_window_filtering(self):
        arr = _notes([(60, 0, 480), (62, 480, 480), (64, 11520, 480)])
        segs = extract_qualified_segments(arr)
        shown = visible_segments(
            segs,
            playhead_sec=0.0,
            window_back_sec=2.0,
            window_ahead_sec=10.0,
        )
        # Both transitions intersect the visible window.
        self.assertEqual(len(shown), 2)
        self.assertEqual(shown, segs)

        # A later window excludes the first transition.
        shown = visible_segments(
            segs,
            playhead_sec=12.0,
            window_back_sec=2.0,
            window_ahead_sec=10.0,
        )
        self.assertEqual(shown, segs[1:])

        # Neither transition intersects this window.
        shown = visible_segments(
            segs,
            playhead_sec=30.0,
            window_back_sec=2.0,
            window_ahead_sec=10.0,
        )
        self.assertEqual(shown, [])


if __name__ == "__main__":
    unittest.main()