import unittest, csv, os, tempfile
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from PySide6.QtWidgets import QApplication
from midi_studio.engine.melodic_note_projection import DisplayNote, DisplayLink, NoteProjection, load_note_projection
from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine.melodic_compact_service import CompactMelodicService
from midi_studio.ui.viewport_melodic_analysis import MelodicAnalysisViewport
from midi_studio.midi.models import TempoPoint, NOTE_DTYPE

class LinkTests(unittest.TestCase):
    def test_frozen_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = CompactMelodicService(EvidenceStore(Path(tmp)/'test.db'))
            for name in ('symphony','sonata','bach','quartet'):
                with self.subTest(name=name):
                    base=Path(os.environ['ML07_FIXTURES'])/name
                    snap=service.get_or_analyze(next(base.glob('*.mid')).read_bytes(),allow_reference_correction=name=='quartet')
                    p=load_note_projection(snap)
                    with (base/'refinement/links.csv').open() as f:
                        expected=[(r['from_id'],r['to_id']) for r in csv.DictReader(f)]
                    self.assertEqual([(l.from_id,l.to_id) for l in p.links],expected)
                    print(name, 'selected links:',len(p.links))
    def test_render(self):
        app=QApplication.instance() or QApplication([])
        view=MelodicAnalysisViewport()
        doc=SimpleNamespace(channels={},notes=np.zeros(0,dtype=NOTE_DTYPE),measure_map=None,ticks_per_beat=480,tempo_map=[TempoPoint(0,0,120,500000)])
        view.set_document(doc)
        ns=tuple(DisplayNote(str(i),0,0,60+i,80,i*480,(i+1)*480,label,False,False) for i,label in enumerate(('supported_melodic','possible_melodic','other','supported_melodic')))
        p=NoteProjection('s','a',ns,(DisplayLink('0','1'),DisplayLink('1','2')))
        self.assertTrue(view.set_projection(p,document=doc,source_id='s',analysis_id='a'))
        self.assertEqual(view._links,((0.,.5,60,61,0,1),))
        view.resize(700,350); view.set_playhead(.4)
        self.assertFalse(view.grab().isNull())
        view.set_document(doc); self.assertEqual(view._links,()); view.close()
