import unittest
from types import SimpleNamespace

import numpy as np
from PySide6.QtWidgets import QApplication
from midi_studio.midi.models import NOTE_DTYPE, TempoPoint
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.ui.viewport_harmony import HarmonyViewport


class HarmonyViewportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.widget = HarmonyViewport()
        self.widget.resize(800, 400)
        notes = np.zeros(5, dtype=NOTE_DTYPE)
        notes['channel'] = [0, 1, 0, 1, 9]
        notes['pitch'] = [60, 43, 66, 84, 36]
        notes['start_tick'] = [0, 0, 480, 960, 480]
        notes['duration_ticks'] = [960, 480, 480, 480, 480]
        notes['velocity'] = 80
        self.doc = SimpleNamespace(notes=notes, key_signatures=[], ticks_per_beat=480,
            tempo_map=[TempoPoint(0, 0., 120., 500000), TempoPoint(480, .5, 60., 1000000)],
            measure_map=build_measure_map(480, 3840, [(0,4,4),(1920,6,8)]),
            prepared_analysis=SimpleNamespace(evidence={'additional_theory': {
                'harmonic_passages': [{'representative_chords': [
                    {'start_tick': 0, 'end_tick': 480, 'label': 'C'}]}]}}))

    def tearDown(self):
        self.widget.close()

    def test_empty_and_populated_render(self):
        self.assertFalse(self.widget.grab().toImage().isNull())
        self.widget.set_document(self.doc)
        image = self.widget.grab().toImage()
        self.assertFalse(image.isNull())
        self.assertEqual(image.width(), 800)
        self.assertEqual(len(self.widget._geometry.notes), 4)
        self.assertEqual(self.widget._stream.cached_indices, ())

    def test_tempo_change_center_and_fixed_range(self):
        self.widget.set_document(self.doc)
        vertical = self.widget._range
        self.widget.set_playhead(1.5, True)
        self.assertEqual(self.widget._center_tick(), 960)
        lo, hi = self.widget._window()
        self.assertEqual((lo+hi)/2, 960)
        self.assertEqual(self.widget._range, vertical)
        self.assertFalse(self.widget.grab().toImage().isNull())

    def test_channel_visibility_preserves_harmonic_evidence(self):
        self.widget.set_document(self.doc)
        index = self.widget._stream
        geometry = self.widget._geometry
        visible = [False] * 16
        visible[1] = True
        self.widget.set_channel_mix(visible, [False]*16, [False]*16)
        self.assertEqual({n.channel for n in geometry.visible_notes(0, 3840, visible)}, {1})
        self.assertIs(self.widget._geometry, geometry)
        self.assertIs(self.widget._stream, index)
        self.assertFalse(self.widget.grab().toImage().isNull())

    def test_unique_staff_noteheads_preserve_octaves_and_repetitions(self):
        notes = np.zeros(6, dtype=NOTE_DTYPE)
        notes['channel'] = [2, 0, 1, 0, 0, 9]
        notes['pitch'] = [60, 60, 60, 72, 60, 60]
        notes['start_tick'] = [0, 0, 0, 0, 480, 0]
        notes['duration_ticks'] = [960, 120, 240, 960, 480, 960]
        notes['velocity'] = 80
        self.doc.notes = notes
        self.widget.set_document(self.doc)
        heads = self.widget._staff_noteheads(0, 960, 300)
        by_key = {(n.start_tick, n.pitch): (n.channel, dim, active)
                  for n, dim, active in heads}
        self.assertEqual(len(heads), 3)
        self.assertEqual(by_key, {(0, 60): (0, False, True),
                                  (0, 72): (0, False, True),
                                  (480, 60): (0, False, False)})
        self.assertEqual(len(self.widget._geometry.notes), 5)
        visible = [True]*16
        visible[0] = False
        self.widget.set_channel_mix(visible, [False]*16, [False]*16)
        heads = self.widget._staff_noteheads(0, 960, 300)
        self.assertEqual(len(heads), 1)
        self.assertEqual((heads[0][0].channel, *heads[0][1:]), (1, False, True))
        muted = [False]*16
        muted[2] = True
        self.widget.set_channel_mix(visible, muted, [False]*16)
        self.assertEqual(self.widget._staff_noteheads(0, 960, 300)[0][1:], (False, False))
        solo = [False]*16
        solo[2] = True
        self.widget.set_channel_mix(visible, muted, solo)
        self.assertEqual(self.widget._staff_noteheads(0, 960, 300)[0][1:], (True, False))
        self.assertFalse(self.widget.grab().toImage().isNull())

    def test_report_refresh_does_not_replace_stream(self):
        self.widget.set_document(self.doc)
        stream = self.widget._stream
        self.doc.prepared_analysis = None
        self.widget.refresh_annotations()
        self.assertIs(self.widget._stream, stream)
        self.assertEqual(stream.cached_indices, ())

    def test_document_replacement(self):
        self.widget.set_document(self.doc)
        self.widget.set_playhead(1.)
        self.widget.set_document(None)
        self.assertIsNone(self.widget._geometry)
        self.assertIsNone(self.widget._stream)
        self.assertEqual(self.widget._playhead, 0.)

    def test_stationary_current_harmony(self):
        notes = np.zeros(6, dtype=NOTE_DTYPE)
        notes['pitch'] = [60, 64, 67, 57, 60, 64]
        notes['start_tick'] = [0, 0, 0, 960, 960, 960]
        notes['duration_ticks'] = 480
        notes['velocity'] = 80
        self.doc.notes = notes
        self.doc.prepared_analysis = None
        self.widget.set_document(self.doc)
        self.widget.set_active(True)
        for sec, expected in [(0., 'C major triad'), (.5, ''),
                              (1.5, 'A minor triad'), (2.5, ''),
                              (0., 'C major triad')]:
            self.widget.set_playhead(sec)
            self.assertEqual(self.widget._harmony_text, expected)
            self.assertFalse(self.widget.grab().toImage().isNull())

    def test_hidden_and_paint_do_not_classify(self):
        from unittest.mock import patch
        self.widget.set_document(self.doc)
        stream = self.widget._stream
        with patch.object(stream, 'advance', wraps=stream.advance) as advance:
            self.widget.set_playhead(1.5, True)
            self.widget.grab()
            advance.assert_not_called()
            self.widget.set_active(True)
            self.assertEqual(advance.call_count, 1)
            self.widget.grab()
            self.assertEqual(advance.call_count, 1)
            self.widget.set_active(False)
            self.assertEqual(stream.cached_indices, ())
            self.widget.set_playhead(0., True)
            advance.assert_called_once()
        self.widget.set_document(None)
        self.assertEqual(self.widget._harmony_text, '')

    def test_prevailing_key_lifecycle(self):
        from unittest.mock import patch
        from midi_studio.score.tonal_landscape import Region
        regions = (Region(0, 1, (0, 'major'), 'strong'),
                   Region(1, 2, (7, 'major'), 'tentative'),
                   Region(2, 3, None, 'unavailable'))
        with patch('midi_studio.ui.viewport_harmony.TonalLandscapeEvaluator') as evaluator:
            evaluator.return_value.evaluate.return_value = regions
            self.widget.set_document(self.doc)
            self.widget.set_playhead(0.)
            evaluator.assert_not_called()
            self.widget.set_active(True)
            self.assertEqual(self.widget._key_text, 'Key: C major')
            self.widget.set_playhead(3.5)
            self.assertEqual(self.widget._key_text, 'Key: G major (tentative)')
            self.assertEqual(self.widget._harmony_text, '')
            # Third measure starts at tick 3360 (6.5 seconds).
            self.widget.set_playhead(6.5)
            self.assertEqual(self.widget._center_tick(), 3360)
            self.assertEqual(self.widget._key_text, 'Key: Uncertain')
            self.widget.set_playhead(0.)
            self.widget.set_channel_mix([False]*16, [True]*16, [False]*16)
            self.widget.grab()
            self.widget.set_active(False)
            self.widget.set_active(True)
            self.assertEqual(self.widget._key_text, 'Key: C major')
            evaluator.return_value.evaluate.assert_called_once_with(0)
            self.widget.set_document(self.doc)
            self.assertEqual(evaluator.return_value.evaluate.call_count, 2)
            self.widget.set_document(None)
            self.assertEqual(self.widget._key_text, '')

    def test_prevailing_key_silent_document(self):
        self.doc.notes = np.zeros(0, dtype=NOTE_DTYPE)
        self.widget.set_document(self.doc)
        self.widget.set_active(True)
        self.assertEqual(self.widget._key_text, 'Key: Uncertain')
        self.assertFalse(self.widget.grab().toImage().isNull())

    def test_shared_primitives_used_without_classification(self):
        from unittest.mock import patch
        from midi_studio.ui import viewport_harmony as module
        self.widget.set_document(self.doc)
        with patch.object(module, 'draw_notehead', wraps=module.draw_notehead) as heads, \
             patch.object(module, 'draw_staff', wraps=module.draw_staff) as staves, \
             patch.object(module, 'draw_glyph', wraps=module.draw_glyph) as glyphs, \
             patch.object(self.widget._stream, 'advance') as advance:
            self.assertFalse(self.widget.grab().toImage().isNull())
            self.assertGreaterEqual(heads.call_count, 4)
            self.assertGreaterEqual(staves.call_count, 2)
            self.assertGreaterEqual(glyphs.call_count, 3)
            advance.assert_not_called()

    def test_visible_layout_ignores_offscreen_extremes(self):
        self.widget.set_document(self.doc)
        heads = self.widget._staff_noteheads(0, 960, 0)
        first = self.widget._display_layout(heads, 28., 318.)
        self.widget._range = (-100, 100)
        self.assertEqual(first, self.widget._display_layout(heads, 28., 318.))
        self.assertGreater(first[1], 0.)
        self.assertEqual(self.widget._display_step(12, True), 14)
        self.assertEqual(self.widget._display_step(8, False), 8)
