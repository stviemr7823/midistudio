import json, unittest, tempfile
from pathlib import Path
from types import SimpleNamespace
from midi_studio.inquiry.protocol import InquiryProtocol
from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine.melodic_compact_service import CompactMelodicService
from test_melodic_service_ml072b2 import midi

class MelodicProtocolTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.snap=CompactMelodicService(EvidenceStore(Path(tmp.name)/'test.sqlite3')).get_or_analyze(midi())
        self.p=InquiryProtocol(SimpleNamespace(identity='b'*64),source_sha256=self.snap.source_id,melodic_snapshot=self.snap)
    def call(self,op,budget=2400,**args):
        raw=self.p.request({'operation':op,'arguments':args},max_bytes=budget)
        self.assertLessEqual(len(raw.encode()),budget)
        return json.loads(raw)['evidence']
    def test_operations(self):
        self.assertEqual(self.call('melodic_overview')['note_labels'],self.snap.manifest()['labels'])
        m=self.call('list_motives')['examples'][0]
        ids=dict(analysis_id=self.snap.analysis_id,motive_id=m['motive_id'])
        self.assertEqual(self.call('motive_occurrences',**ids)['total'],m['ensemble_occurrences'])
        self.call('motive_variants',**ids)
        self.call('melodic_passages',first=1,last=4)
        self.call('examine_melodic_material',first=1,last=4,channel=1)
    def test_budget_and_pagination(self):
        args=dict(first=1,last=4)
        for budget in (512,1000,1500,2400,6000):
            try: p=self.call('examine_melodic_material',budget,**args)
            except ValueError:
                self.assertLess(budget,1500); continue
            if p['next_offset'] is not None:
                self.assertEqual(p['next_offset'],len(p['examples']))
                if p['examples']:
                    nextp=self.call('examine_melodic_material',2400,offset=p['next_offset'],**args)
                    self.assertNotIn(nextp['examples'][0]['record_id'],[r['record_id'] for r in p['examples']])
    def test_invalid_and_unavailable(self):
        for op,args in [('list_motives',{'limit':True}),('list_motives',{'sql':'select'}),('melodic_passages',{'first':1,'last':65}),('motive_occurrences',{'analysis_id':'x','motive_id':'M00001'}),('motive_variants',{'analysis_id':'0'*64,'motive_id':'M00001'})]:
            with self.assertRaises(ValueError): self.call(op,**args)
        self.p=InquiryProtocol(SimpleNamespace(identity='b'*64),source_sha256='a'*64,melodic_snapshot=self.snap)
        self.assertEqual(self.call('melodic_overview')['status'],'unavailable')
        with self.assertRaises(ValueError): self.call('list_motives',offset=-1)

    def test_interval_filter(self):
        candidate=self.call('list_motives')['examples'][0]
        pattern=candidate['intervals']
        match=self.call('list_motives',intervals=pattern)
        self.assertEqual(match['intervals_filter'],pattern)
        self.assertGreater(match['total'],0)
        self.assertTrue(all(m['intervals']==pattern for m in match['examples']))
        self.assertIn(candidate['motive_id'],[m['motive_id'] for m in match['examples']])
        self.assertEqual(self.call('list_motives',intervals=[127]*32)['total'],0)
        for invalid in (None,[],[True],[128],[-128],[1.5],'0,0,-3',[0]*33):
            with self.assertRaises(ValueError): self.call('list_motives',intervals=invalid)

    def test_frozen_minor_third(self):
        import os
        source=next((Path(os.environ['ML07_FIXTURES'])/'symphony').glob('*.mid')).read_bytes()
        snap=CompactMelodicService(self.snap._store).get_or_analyze(source)
        self.p=InquiryProtocol(SimpleNamespace(identity='b'*64),source_sha256=snap.source_id,melodic_snapshot=snap)
        found=[]; offset=0
        while offset is not None:
            page=self.call('list_motives',intervals=[0,0,-3],offset=offset)
            self.assertTrue(page['examples'])
            found.extend(page['examples']); offset=page['next_offset']
        m=next(m for m in found if m['motive_id']=='M00002')
        self.assertEqual((m['ensemble_occurrences'],m['instrumental_occurrences']),(75,242))
