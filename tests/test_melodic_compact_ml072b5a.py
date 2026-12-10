import io, os, unittest, hashlib
from pathlib import Path
from dataclasses import replace
from collections import defaultdict
from fractions import Fraction
import mido
from midi_studio.score.melodic.pipeline import analyze_melodic
from midi_studio.engine.melodic_compact import project_melodic, verify_projection
from midi_studio.engine.evidence_store import canonical_json

class CompactTests(unittest.TestCase):
    def check(self,data,correction=False):
        sha=hashlib.sha256(data).hexdigest(); e=analyze_melodic(data,allow_reference_correction=correction)
        records=project_melodic(e,sha); verify_projection(records,sha)
        self.assertEqual(records,project_melodic(e,sha))
        groups=defaultdict(list)
        for r in records[1:]: groups[r.category.removeprefix('melodic.compact.')].append(r.payload)
        self.assertEqual([r['source'] for r in groups['note']],e.source.notes)
        self.assertEqual({r['evidence']['note_id']:r['evidence'] for r in groups['note']},{r['note_id']:r for r in e.final.note_evidence})
        for cat,key,review,left,right in [('fragment','fragment','review',e.presence.fragments,e.consolidation.fragment_review),('motive','motive','priority',e.recurrence.motives,e.consolidation.motive_priority),('occurrence','occurrence','review',e.recurrence.occurrences,e.consolidation.occurrence_review)]:
            self.assertEqual([r[key] for r in groups[cat]],left)
            self.assertEqual({r[review]['id']:r[review] for r in groups[cat]},{r['id']:r for r in right})
        for cat,expected in [('membership',e.presence.note_membership),('doubling',e.presence.doubling),('part_summary',e.presence.part_summary),('passage',e.consolidation.passages),('variant',e.recurrence.variants),('selected_link',e.refinement.links),('alternative_link',e.refinement.alternatives),('path',e.refinement.paths),('transfer',e.final.transfers)]: self.assertEqual(groups[cat],expected)
        for r in records:
            if r.category=='melodic.compact.note':
                n=r.payload['source']; self.assertEqual(r.channel,n['channel']); self.assertIsNotNone(r.measure_start)
                a=e.source.measures[r.measure_start-1]; b=e.source.measures[r.measure_end-1]
                self.assertLessEqual(Fraction(a['start']),n['start']); self.assertGreater(Fraction(a['end']),n['start']); self.assertLess(Fraction(b['start']),n['end']); self.assertGreaterEqual(Fraction(b['end']),n['end'])
        with self.assertRaises(ValueError): verify_projection(records[:-1],sha)
        with self.assertRaises(ValueError): verify_projection(records,'0'*64)
        with self.assertRaises(ValueError): verify_projection([records[0],replace(records[1],payload={'altered':True}),*records[2:]],sha)
        print('COMPACT',sha,len(records),sum(len(canonical_json(r.payload).encode()) for r in records),flush=True)
    def test_frozen(self):
        for name in ('symphony','sonata','bach','quartet'):
            with self.subTest(name=name): self.check(next((Path(os.environ['ML07_FIXTURES'])/name).glob('*.mid')).read_bytes(),name=='quartet')
    def test_empty_and_percussion(self):
        for drums in (False,True):
            m=mido.MidiFile(); t=m.add_track()
            if drums:
                t.append(mido.Message('note_on',channel=9,note=36,velocity=80)); t.append(mido.Message('note_off',channel=9,note=36,time=120))
            b=io.BytesIO(); m.save(file=b); self.check(b.getvalue())
