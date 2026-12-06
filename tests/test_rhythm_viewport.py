import unittest
from types import SimpleNamespace

import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage
from midi_studio.midi.models import NOTE_DTYPE, TempoPoint
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.ui.viewport_rhythm import RhythmViewport


class RhythmViewportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.widget = RhythmViewport()
        self.widget.resize(800, 320)
        notes = np.zeros(4, dtype=NOTE_DTYPE)
        notes['channel'] = [0, 0, 0, 9]
        notes['start_tick'] = [0, 0, 480, 480]
        notes['velocity'] = 80
        self.doc = SimpleNamespace(notes=notes, ticks_per_beat=480,
            tempo_map=[TempoPoint(0, 0., 120., 500000), TempoPoint(480, .5, 60., 1000000)],
            channels={0: SimpleNamespace(display_name='Violin'), 9: SimpleNamespace(display_name='Percussion')},
            measure_map=build_measure_map(480, 3840, [(0,4,4),(1920,6,8)]))

    def tearDown(self):
        self.widget.close()

    def test_empty_and_populated_render(self):
        self.assertFalse(self.widget.grab().toImage().isNull())
        self.widget.set_document(self.doc)
        image = self.widget.grab().toImage()
        self.assertFalse(image.isNull())
        self.assertEqual(image.width(), 800)

    def test_tempo_change_center(self):
        self.widget.set_document(self.doc)
        self.widget.set_playhead(1.5, True)
        self.assertEqual(self.widget._center_tick(), 960)
        lo, hi = self.widget._window()
        self.assertEqual((lo + hi) / 2, 960)

    def test_visibility_and_consolidation(self):
        self.widget.set_document(self.doc)
        geometry = self.widget._geometry
        self.assertEqual(geometry.lanes[0].ticks.tolist(), [0,480])
        visible = [True] * 16
        visible[0] = False
        self.widget.set_channel_mix(visible, [False]*16, [False]*16)
        self.assertIs(self.widget._geometry, geometry)
        self.assertEqual([l.channel for l in geometry.visible_lanes(visible)], [9])
        self.assertFalse(self.widget.grab().toImage().isNull())

    def test_document_replacement(self):
        self.widget.set_document(self.doc)
        self.widget.set_playhead(1.)
        self.widget.set_document(None)
        self.assertEqual(self.widget._geometry.lanes, ())
        self.assertEqual(self.widget._playhead, 0.)
        self.assertIsNone(self.widget._grid)
