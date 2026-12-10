import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import numpy as np
from PySide6.QtWidgets import QApplication, QWidget
from midi_studio.ui.viewport_tabs import TabbedViewport3D
from midi_studio.engine.melodic_note_projection import DisplayNote, NoteProjection, DisplayLink
from midi_studio.midi.models import TempoPoint, NOTE_DTYPE

class MotivicDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_shared_projection_and_independent_flags(self):
        with patch('midi_studio.ui.viewport_tabs.PerformanceWindow') as perf:
            perf.return_value.workspace = Mock()
            tabs = TabbedViewport3D(QWidget())
            try:
                view = tabs.melodic_analysis_view
                doc = SimpleNamespace(channels={}, notes=np.zeros(0,dtype=NOTE_DTYPE), measure_map=None, ticks_per_beat=480, tempo_map=[TempoPoint(0,0,120,500000)])
                view.set_document(doc)
                ns = (DisplayNote('a',0,0,60,80,0,480,'other',True,False), DisplayNote('b',0,0,62,80,480,960,'supported_melodic',False,False))
                p = NoteProjection('s','a',ns)
                self.assertTrue(view.set_projection(p, document=doc, source_id='s', analysis_id='a'))
                geometry = view._notes
                self.assertEqual(tabs.pitch_mode_combo.currentData(), 'melodic_runs')
                tabs.set_view_mode('Motivic Analysis')
                self.assertIs(tabs.stack.currentWidget(), view)
                self.assertTrue(view._motivic_mode)
                self.assertIs(view._notes, geometry)
                self.assertEqual([view._note_opacity_for(n,False) for n in geometry], [255,88])
                self.assertGreater(view._note_height_for(geometry[0],10),view._note_height_for(geometry[1],10))
                self.assertLess(view._note_opacity_for(geometry[0],True),255)
                painter=Mock(); view._paint_overlay(painter,None,None,10,0,1); painter.drawLine.assert_not_called()
                view.resize(700,350); self.assertFalse(view.grab().isNull())
                tabs.set_view_mode('Melodic Analysis')
                self.assertFalse(view._motivic_mode)
                self.assertIs(view._projection,p)
                self.assertEqual([view._note_opacity_for(n,False) for n in geometry], [88,255])
                tabs.set_view_mode('rhythm'); self.assertIs(tabs.stack.currentWidget(),tabs.rhythm_view)
                tabs.set_view_mode('harmony'); self.assertIs(tabs.stack.currentWidget(),tabs.harmony_view)
                view.set_document(doc); self.assertIsNone(view._projection)
            finally:
                tabs.close()
