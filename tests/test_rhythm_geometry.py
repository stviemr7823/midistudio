import unittest

import numpy as np

from midi_studio.midi.models import NOTE_DTYPE, empty_notes_array
from midi_studio.ui.rhythm_geometry import build_rhythm_geometry


def notes(*events):
    result = np.zeros(len(events), dtype=NOTE_DTYPE)
    for row, (channel, tick, pitch, velocity) in zip(result, events):
        row['channel'] = channel
        row['start_tick'] = tick
        row['pitch'] = pitch
        row['velocity'] = velocity
    return result


class RhythmGeometryTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(build_rhythm_geometry(empty_notes_array()).lanes, ())

    def test_chord_consolidation_and_sorting(self):
        source = notes((0, 121, 60, 90), (0, 0, 64, 30),
                       (0, 0, 67, 100), (0, 0, 60, 90))
        before = source.copy()
        geometry = build_rhythm_geometry(source)
        self.assertEqual(geometry.lanes[0].ticks.tolist(), [0, 121])
        np.testing.assert_array_equal(source, before)

    def test_independent_channels_and_percussion(self):
        geometry = build_rhythm_geometry(notes((9, 17, 36, 80),
            (15, 17, 65, 70), (2, 17, 72, 90), (9, 17, 38, 80)))
        self.assertEqual([l.channel for l in geometry.lanes], [2, 9, 15])
        self.assertTrue(all(l.ticks.tolist() == [17] for l in geometry.lanes))

    def test_zero_velocity_excluded(self):
        geometry = build_rhythm_geometry(notes((0, 0, 60, 90),
            (0, 192, 60, 0), (1, 20, 65, 0)))
        self.assertEqual(len(geometry.lanes), 1)
        self.assertEqual(geometry.lanes[0].ticks.tolist(), [0])

    def test_visibility_does_not_change_geometry(self):
        geometry = build_rhythm_geometry(notes((0, 0, 60, 90), (9, 3, 36, 90)))
        visible = [True] * 16
        visible[0] = False
        self.assertEqual([l.channel for l in geometry.visible_lanes(visible)], [9])
        self.assertEqual(len(geometry.visible_lanes([True] * 16)), 2)
        with self.assertRaises(ValueError):
            geometry.visible_lanes([])

    def test_exact_window_boundaries(self):
        lane = build_rhythm_geometry(notes(*[(0, t, 60, 90) for t in (0, 13, 29, 80)])).lanes[0]
        self.assertEqual(lane.visible_ticks(13, 29).tolist(), [13, 29])
        self.assertEqual(lane.visible_ticks(13.5, 79).tolist(), [29])
        self.assertEqual(lane.visible_ticks(29, 13).size, 0)
        self.assertEqual(lane.visible_ticks(-20, -1).size, 0)

    def test_long_composition_window_is_read_only_view(self):
        source = np.zeros(200000, dtype=NOTE_DTYPE)
        source['velocity'] = 80
        source['start_tick'] = np.arange(len(source), dtype=np.int64) * 7
        lane = build_rhythm_geometry(source).lanes[0]
        window = lane.visible_ticks(700000, 700028)
        self.assertEqual(window.tolist(), [700000, 700007, 700014, 700021, 700028])
        self.assertTrue(np.shares_memory(window, lane.ticks))
        self.assertFalse(window.flags.writeable)
        source['start_tick'] = 0
        self.assertEqual(window[0], 700000)

    def test_invalid_evidence_rejected(self):
        for event in ((16, 0, 60, 80), (0, -1, 60, 80)):
            with self.subTest(event=event), self.assertRaises(ValueError):
                build_rhythm_geometry(notes(event))
