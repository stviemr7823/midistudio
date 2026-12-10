from contextlib import closing
import io, os, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import mido
from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine.melodic_service import MelodicService, MelodicCacheIntegrityError
from midi_studio.engine import melodic_service

def midi(pitch=60, drums=False):
    m=mido.MidiFile(); t=m.add_track()
    if pitch is not None:
        for n in [pitch,pitch+2,pitch+4,pitch]*2:
            t.append(mido.Message('note_on', channel=9 if drums else 0, note=n, velocity=80))
            t.append(mido.Message('note_off', channel=9 if drums else 0, note=n, time=120))
    b=io.BytesIO(); m.save(file=b); return b.getvalue()

class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'test.sqlite3'; self.store=EvidenceStore(self.path); self.service=MelodicService(self.store)
    def check_roundtrip(self,data,correction=False):
        cold=self.service.get_or_analyze(data,allow_reference_correction=correction)
        self.assertFalse(cold.cache_hit)
        with patch.object(melodic_service,'analyze_melodic',side_effect=AssertionError('warm analysis')):
            warm=MelodicService(EvidenceStore(self.path)).get_or_analyze(data,allow_reference_correction=correction)
        self.assertTrue(warm.cache_hit); self.assertEqual(cold.analysis_id,warm.analysis_id); self.assertEqual(cold.evidence,warm.evidence)
        self.assertTrue(self.store.verify_snapshot(cold.analysis_id)['valid'])
        return cold
    def test_synthetic(self):
        for data in (midi(),midi(None),midi(36,True)):
            self.assertIsNone(self.service.lookup(data)); self.check_roundtrip(data)
    def test_identity(self):
        data=midi(); a=self.check_roundtrip(data)
        self.assertIsNone(self.service.lookup(midi(61)))
        self.assertIsNone(self.service.lookup(data,allow_reference_correction=True))
        self.assertNotEqual(a.analysis_id,self.service.identities(data,allow_reference_correction=True)[1].analysis_id)
    def test_corruption(self):
        data=midi(); a=self.check_roundtrip(data)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('UPDATE evidence SET payload_json=? WHERE analysis_id=? AND ordinal=0',('{}',a.analysis_id))
        with patch.object(melodic_service,'analyze_melodic',side_effect=AssertionError('silent repair')):
            with self.assertRaises(MelodicCacheIntegrityError): self.service.get_or_analyze(data)
    def test_failed_publication(self):
        data=midi(); aid=self.service.identities(data)[1].analysis_id
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON evidence WHEN NEW.ordinal=2 BEGIN SELECT RAISE(ABORT,'injected failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.service.get_or_analyze(data)
        self.assertIsNone(self.store.analysis(aid)); self.assertEqual(list(self.store.iter_records(aid)),[])
        with closing(sqlite3.connect(self.path)) as db, db: db.execute('DROP TRIGGER fail_insert')
        self.check_roundtrip(data)
    def test_frozen(self):
        for name in ('sonata','bach','quartet','symphony'):
            with self.subTest(name=name):
                data=next((Path(os.environ['ML07_FIXTURES'])/name).glob('*.mid')).read_bytes()
                self.check_roundtrip(data,name=='quartet')
