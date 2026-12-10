import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import mido
from midi_studio.midi.working_copy import WorkingMidi
from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine.melodic_compact_service import CompactMelodicService
from midi_studio.engine import melodic_compact_service as module
from midi_studio.engine.melodic_working import WorkingMelodicEvidence

class WorkingMelodicTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name); self.path=self.root/'sample.mid'
        midi=mido.MidiFile(); track=midi.add_track()
        track.append(mido.Message('program_change',program=40))
        for pitch in (60,62,64,65):
            track.append(mido.Message('note_on',note=pitch,velocity=80))
            track.append(mido.Message('note_off',note=pitch,time=480))
        midi.save(self.path)
        self.doc=WorkingMidi(self.path,cache_root=self.root); self.addCleanup(self.doc.close)
        self.binding=WorkingMelodicEvidence(self.doc)
        self.service=CompactMelodicService(EvidenceStore(self.root/'cache.db'))
    def load(self):
        r=self.binding.capture(); s=self.service.get_or_analyze(r.data)
        self.assertTrue(self.binding.accept(r,s)); self.assertIs(self.binding.current,s)
        return r,s
    def edit(self):
        self.doc.edit(lambda midi: setattr(midi.tracks[0][0],'program',71))
    def test_edit_undo_redo_revert(self):
        original, first=self.load(); self.edit()
        self.assertIsNone(self.binding.current)
        self.assertFalse(self.binding.accept(original,first))
        self.assertIsNone(self.service.lookup(self.binding.capture().data))
        edited, second=self.load(); self.assertNotEqual(first.analysis_id,second.analysis_id)
        with patch.object(module,'analyze_melodic',side_effect=AssertionError('unexpected analysis')):
            self.doc.undo(); self.assertIsNone(self.binding.current)
            self.assertEqual(self.load()[1].analysis_id,first.analysis_id)
            self.doc.redo(); self.assertEqual(self.load()[1].analysis_id,second.analysis_id)
            self.doc.revert(); self.assertEqual(self.load()[1].analysis_id,first.analysis_id)
    def test_late_wrong_document_and_configuration(self):
        r,s=self.load(); self.edit(); self.doc.undo()
        self.assertFalse(self.binding.accept(r,s)) # same bytes, obsolete request
        other=WorkingMelodicEvidence(self.doc)
        self.assertFalse(other.accept(self.binding.capture(),s))
        fresh=self.binding.capture()
        wrong=self.service.get_or_analyze(fresh.data,allow_reference_correction=True)
        self.assertFalse(self.binding.accept(fresh,wrong))
        self.assertTrue(self.binding.accept(fresh,s))
        self.doc.close(); self.assertIsNone(self.binding.current)
    def test_noop_failed_and_save(self):
        r,s=self.load(); self.assertFalse(self.doc.edit(lambda midi: None))
        self.assertIs(self.binding.current,s)
        def fail(midi): raise ValueError('rejected')
        with self.assertRaises(ValueError): self.doc.edit(fail)
        self.assertIs(self.binding.current,s)
        self.edit(); r,s=self.load()
        dest=self.root/'saved.mid'; self.doc.save(self.doc.plan_save(dest))
        self.assertIs(self.binding.current,s)
        self.assertEqual(dest.read_bytes(),r.data)
    def test_external_source_and_effective_bytes(self):
        r,s=self.load(); self.path.write_bytes(b'not the working copy')
        self.assertEqual(self.binding.capture().data,r.data)
        self.assertIs(self.binding.current,s)
        self.edit(); self.assertFalse(self.binding.accept(self.binding.capture(),s))
