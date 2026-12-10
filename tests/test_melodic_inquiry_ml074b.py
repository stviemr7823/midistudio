import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine import melodic_compact_service as service
from midi_studio.inquiry.melodic import MelodicInquiry, encode, _part_labels
from test_melodic_service_ml072b2 import midi

class InquiryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.store=EvidenceStore(Path(tmp.name)/'test.sqlite3')
        self.service=service.CompactMelodicService(self.store)
    def check(self,data,correction=False):
        snap=self.service.get_or_analyze(data,allow_reference_correction=correction)
        a=MelodicInquiry(snap,source_id=snap.source_id)
        labels=_part_labels(snap.record('melodic.compact.source:0',max_payload_bytes=1048576).payload['parts'])
        with patch.object(service,'analyze_melodic',side_effect=AssertionError('detector')), patch.object(EvidenceStore,'publish',side_effect=AssertionError('write')):
            self.assertEqual(a.overview()['note_labels'],snap.manifest()['labels'])
            motives=a.list_motives(max_bytes=2400)
            self.assertLessEqual(len(encode(motives)),2400)
            self.assertEqual(motives,a.list_motives(max_bytes=2400))
            for m in motives['examples']:
                self.assertEqual(m['motive_id'],snap.record(m['record_id']).payload['motive']['id'])
                for fn in (a.motive_occurrences,a.motive_variants):
                    p=fn(analysis_id=snap.analysis_id,motive_id=m['motive_id'],max_bytes=2400)
                    self.assertLessEqual(len(encode(p)),2400)
                    for row in p['examples']:
                        if fn==a.motive_occurrences:
                            self.assertEqual(row['motive_id'],m['motive_id'])
                            self.assertEqual(row['part_names'],[labels.get(pid,pid) for pid in row['parts']])
                        else: self.assertIn(m['motive_id'],(row['a'],row['b']))
                self.assertEqual(a.motive_occurrences(analysis_id=snap.analysis_id,motive_id=m['motive_id'])['total'],m['ensemble_occurrences'])
            for p in (a.melodic_passages(first=1,last=4),a.examine_melodic_material(first=1,last=4,channel=1)):
                self.assertLessEqual(len(encode(p)),2400)
                for row in p['examples']:
                    self.assertEqual(row['part_name'],labels.get(row['part'],row['part']))
                    self.assertLessEqual(row['measure_start'],4); self.assertGreaterEqual(row['measure_end'],1)
            with self.assertRaises(ValueError): a.motive_occurrences(analysis_id='wrong',motive_id='M00001')
            self.assertEqual(a.motive_variants(analysis_id=snap.analysis_id,motive_id='M999999999')['status'],'unknown_motive')
            with self.assertRaises(ValueError): a.examine_melodic_material(first=2,last=1)
            with self.assertRaises(ValueError): a.list_motives(limit=True)
        return a
    def test_names(self):
        labels=_part_labels({'1:0':{'track':1,'channel':0,'name':'  Violin  '},
                             '2:1':{'track':2,'channel':1,'name':'Violin'},
                             '3:2':{'track':3,'channel':2,'name':' '},
                             '4:3':{'track':4,'channel':3,'name':'  Solo   flute '}})
        self.assertEqual(labels,{'1:0':'Violin (track 1, ch 1)', '2:1':'Violin (track 2, ch 2)', '3:2':'track 3, ch 3','4:3':'Solo flute'})
    def test_synthetic(self):
        a=self.check(midi()); self.assertGreater(a.list_motives()['total'],0)
        p=a.examine_melodic_material(first=1,last=4,limit=1)
        q=a.examine_melodic_material(first=1,last=4,offset=p['next_offset'],limit=1)
        self.assertNotEqual(p['examples'][0]['record_id'],q['examples'][0]['record_id'])
    def test_empty_percussion(self):
        for data in (midi(None),midi(36,True)):
            self.assertEqual(self.check(data).list_motives()['total'],0)
    def test_unavailable(self):
        self.assertEqual(MelodicInquiry(None,source_id='x').overview()['status'],'unavailable')
        snap=self.service.get_or_analyze(midi())
        self.assertEqual(MelodicInquiry(snap,source_id='x').list_motives()['reason'],'incompatible_source')
    def test_frozen(self):
        root=Path(os.environ['ML07_FIXTURES'])
        for name in ('symphony','sonata','bach','quartet'):
            with self.subTest(name=name): self.check(next((root/name).glob('*.mid')).read_bytes(),name=='quartet')
