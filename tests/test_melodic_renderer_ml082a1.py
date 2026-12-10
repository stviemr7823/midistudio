import unittest
from types import SimpleNamespace
import numpy as np
from PySide6.QtWidgets import QApplication
from midi_studio.engine.melodic_note_projection import DisplayNote, NoteProjection
from midi_studio.ui.viewport_melodic_analysis import MelodicAnalysisViewport
from midi_studio.midi.models import TempoPoint, NOTE_DTYPE

class ProjectionRendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_geometry_and_invalidation(self):
        view = MelodicAnalysisViewport()
        doc = SimpleNamespace(channels={}, notes=np.zeros(0, dtype=NOTE_DTYPE),
            measure_map=None, ticks_per_beat=480,
            tempo_map=[TempoPoint(0,0,120,500000), TempoPoint(480,.5,60,1000000)])
        view.set_document(doc)
        notes = (DisplayNote('a',0,0,60,80,0,960,'supported_melodic',True,False),
                 DisplayNote('b',1,0,60,80,0,960,'possible_melodic',False,True),
                 DisplayNote('c',1,9,40,80,0,480,'other',False,False))
        p = NoteProjection('source','analysis',notes)
        self.assertFalse(view.set_projection(p,document=doc,source_id='wrong',analysis_id='analysis'))
        self.assertTrue(view.set_projection(p,document=doc,source_id='source',analysis_id='analysis'))
        self.assertEqual(list(view._notes['source_index']),[0,1])
        self.assertEqual(list(view._notes['classification']),[2,1])
        self.assertEqual(list(view._ends),[1.5,1.5])
        self.assertFalse(view._notes.flags.writeable)
        self.assertGreater(view._note_opacity_for(view._notes[0],False),view._note_opacity_for(view._notes[1],False))
        view.resize(700,350)
        view.set_playhead(.4)
        self.assertFalse(view.grab().isNull())
        view.set_document(doc)
        self.assertIsNone(view._projection)
        self.assertIsNone(view._notes)
        self.assertFalse(view.set_projection(p,document=object(),source_id='source',analysis_id='analysis'))
        empty=NoteProjection('source','analysis',())
        self.assertTrue(view.set_projection(empty,document=doc,source_id='source',analysis_id='analysis'))
        self.assertIs(view._projection,empty)
        self.assertIsNone(view._notes)
        view.close()
