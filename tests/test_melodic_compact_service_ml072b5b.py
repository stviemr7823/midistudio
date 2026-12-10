import os, sqlite3, tempfile, unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine.melodic_service import MelodicService, MelodicCacheIntegrityError
from midi_studio.engine.melodic_compact_service import CompactMelodicService
from midi_studio.engine import melodic_compact_service as module
from midi_studio.engine.melodic_compact import project_melodic, verify_projection
from test_melodic_service_ml072b2 import midi

class CompactServiceTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'cache.db'; self.store=EvidenceStore(self.path)
        self.service=CompactMelodicService(self.store)
    def check(self,data,correction=False):
        cold=self.service.get_or_analyze(data,allow_reference_correction=correction)
        self.assertFalse(cold.cache_hit)
        expected=project_melodic(module.analyze_melodic(data,allow_reference_correction=correction),cold.source_id)
        self.assertEqual(list(self.store.iter_records(cold.analysis_id)),expected)
        self.assertEqual(cold.manifest(),verify_projection(expected,cold.source_id))
        with patch.object(module,'analyze_melodic',side_effect=AssertionError('warm analysis')), patch.object(EvidenceStore,'iter_records',side_effect=AssertionError('full reconstruction')):
            warm=CompactMelodicService(EvidenceStore(self.path)).get_or_analyze(data,allow_reference_correction=correction)
            self.assertTrue(warm.cache_hit); self.assertEqual(warm.analysis_id,cold.analysis_id)
            with patch.object(EvidenceStore,'verify_snapshot',side_effect=AssertionError('repeated verification')):
                page=warm.query('note',limit=5)
                self.assertEqual(page['records'],self.store.query(cold.analysis_id,category='melodic.compact.note',limit=5)['records'])
                if page['records']:
                    record=page['records'][0]; self.assertEqual(warm.record(record.record_id),record)
                    lo=record.measure_start; hi=record.measure_end
                    expected_notes=[r for r in expected if r.category=='melodic.compact.note' and r.channel==record.channel and r.measure_start<=hi and r.measure_end>=lo]
                    expected_notes.sort(key=lambda r:(r.measure_start,r.measure_end,int(r.record_id.rsplit(':',1)[1])))
                    actual=warm.query('note',measure_start=lo,measure_end=hi,channel=record.channel,limit=5)
                    self.assertEqual(actual['records'],expected_notes[:5])
                    blocked=warm.query('note',max_payload_bytes=1)
                    self.assertEqual(blocked['records'],[]); self.assertIsNotNone(blocked['blocked_record']); self.assertEqual(blocked['next_offset'],0)
        return cold
    def test_frozen(self):
        for name in ('sonata','bach','quartet','symphony'):
            with self.subTest(name=name): self.check(next((Path(os.environ['ML07_FIXTURES'])/name).glob('*.mid')).read_bytes(),name=='quartet')
    def test_synthetic_and_identity(self):
        for data in (midi(),midi(None),midi(36,True)):
            self.assertIsNone(self.service.lookup(data)); self.check(data)
        data=midi(); full=MelodicService(self.store).get_or_analyze(data); compact=self.service.lookup(data)
        self.assertNotEqual(full.analysis_id,compact.analysis_id)
        self.assertIsNone(self.service.lookup(midi(61))); self.assertIsNone(self.service.lookup(data,allow_reference_correction=True))
        with self.assertRaises(ValueError): compact.query('not-a-category')
        with self.assertRaises(ValueError): compact.query('note',max_payload_bytes=1048577)
        with self.assertRaises(ValueError): compact.record('melodic.manifest')
        page=compact.query('note',limit=2); second=compact.query('note',limit=2,offset=page['next_offset'])
        self.assertFalse(set(r.record_id for r in page['records']) & set(r.record_id for r in second['records']))
    def test_corruption(self):
        data=midi(); cold=self.service.get_or_analyze(data)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('UPDATE evidence SET payload_json=? WHERE analysis_id=? AND ordinal=1',('{}',cold.analysis_id))
        with patch.object(module,'analyze_melodic',side_effect=AssertionError('silent repair')):
            with self.assertRaises(MelodicCacheIntegrityError): self.service.get_or_analyze(data)
    def test_rollback(self):
        data=midi(); aid=self.service.identities(data)[1].analysis_id
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON evidence WHEN NEW.ordinal=2 BEGIN SELECT RAISE(ABORT,'injected failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.service.get_or_analyze(data)
        self.assertIsNone(self.store.analysis(aid)); self.assertEqual(list(self.store.iter_records(aid)),[])
