import csv, os, json, tempfile, unittest, time, sys
from pathlib import Path
from collections import Counter, defaultdict
from unittest.mock import patch
from dataclasses import replace
from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine.melodic_compact_service import CompactMelodicService
from midi_studio.engine import melodic_compact_service
from midi_studio.engine.melodic_note_projection import load_note_projection
from midi_studio.midi.source import extract_midi_bytes
from test_melodic_service_ml072b2 import midi

class ProjectionTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.service=CompactMelodicService(EvidenceStore(Path(temp.name)/'test.db'))
    def project(self,snapshot):
        with patch.object(melodic_compact_service,'analyze_melodic',side_effect=AssertionError('detector')), patch.object(EvidenceStore,'publish',side_effect=AssertionError('write')), patch.object(EvidenceStore,'query',side_effect=AssertionError('pagination')), patch.object(EvidenceStore,'iter_records',side_effect=AssertionError('full reconstruction')):
            return load_note_projection(snapshot)
    def test_synthetic(self):
        self.assertIsNone(load_note_projection(None))
        for data,count in [(midi(),8),(midi(None),0),(midi(36,True),8)]:
            s=self.service.get_or_analyze(data); p=self.project(s)
            self.assertEqual(len(p.notes),count)
            self.assertEqual(p,self.project(s))
            self.assertEqual(p.source_id,s.source_id)
            self.assertEqual(p.analysis_id,s.analysis_id)
            with self.assertRaises(ValueError): self.project(replace(s,source_id='wrong'))
    def test_frozen(self):
        results=[]
        for name in ('symphony','sonata','bach','quartet'):
            with self.subTest(name=name):
                base=Path(os.environ['ML07_FIXTURES'])/name
                data=next(base.glob('*.mid')).read_bytes()
                s=self.service.get_or_analyze(data,allow_reference_correction=name=='quartet')
                start=time.perf_counter(); p=self.project(s); elapsed=time.perf_counter()-start
                with (base/'source/notes.csv').open(newline='') as f: source={r['id']:r for r in csv.DictReader(f)}
                with (base/'final/note_evidence.csv').open(newline='') as f: evidence={r['note_id']:r for r in csv.DictReader(f)}
                self.assertEqual(set(source),{n.note_id for n in p.notes})
                self.assertEqual(len(source),len(p.notes))
                for n in p.notes:
                    r=source[n.note_id]; e=evidence[n.note_id]
                    self.assertEqual((n.track,n.channel,n.pitch,n.velocity,n.start_tick,n.end_tick),tuple(int(r[k]) for k in ('track','channel','pitch','velocity','start','end')))
                    self.assertEqual((n.label,n.supported_motivic,n.conflict),(e['label'],bool(int(e['supported_motivic'])),bool(int(e['conflict']))))
                legacy=extract_midi_bytes(data).notes
                keys=Counter((int(n['channel']),int(n['pitch']),int(n['start_tick']),int(n['start_tick'])+int(n['duration_ticks']),int(n['velocity'])) for n in legacy)
                groups=defaultdict(list)
                for n in p.notes: groups[n.geometry_key].append(n)
                projected=Counter({k:len(v) for k,v in groups.items()})
                results.append(dict(fixture=name,notes=len(p.notes),legacy_notes=len(legacy),seconds=elapsed,
                  shallow_projection_bytes=sys.getsizeof(p)+sys.getsizeof(p.notes)+sum(sys.getsizeof(n) for n in p.notes),
                  unique_shared_keys=sum(v==1 and keys[k]==1 for k,v in projected.items()),
                  duplicate_projection_keys=sum(v>1 for v in projected.values()),
                  duplicate_legacy_keys=sum(v>1 for v in keys.values()),
                  conflicting_duplicate_keys=sum(len({(n.label,n.supported_motivic,n.conflict) for n in ns})>1 for ns in groups.values()),
                  unmatched_projected_notes=sum((projected-keys).values()), unmatched_legacy_notes=sum((keys-projected).values()),reference_correction=name=='quartet'))
        Path(os.environ['ML08_METRICS']).write_text(json.dumps(results,indent=2)+'\n')
