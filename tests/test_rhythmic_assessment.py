import unittest
from copy import deepcopy
from midi_studio.score.rhythmic_assessment import *

def data():
    return {'cells':[dict(bar_1=1,meter='2/4',start='0',end='192',partial=False)],'rows':[dict(cell=0,channel=0,onsets=2,note_ticks='192',phases={'0':1,'1/2':1},grid={'beat_start':1,'binary_grid':1}),dict(cell=0,channel=1,onsets=1,note_ticks='96',phases={'1/2':1},grid={'binary_grid':1})], 'unsupported_measures':[]}
class AssessmentTests(unittest.TestCase):
    def test_compare(self): self.assertTrue(compare(4,[1]*8,1)['flag'])
    def test_floor(self): self.assertFalse(compare(1.1,[1]*8,1)['flag'])
    def test_small_population(self): self.assertIsNone(compare(4,[1]*7,1))
    def test_measure(self):
        f=measure_rows(data())[0]['features']; self.assertEqual(f['distinct_positions_per_beat'],2); self.assertEqual(f['offbeat_share'],2/3); self.assertEqual(f['mean_sounding_notes'],1.5)
    def test_percussion(self):
        d=data(); d['rows'].append(dict(d['rows'][0],channel=9)); self.assertEqual(measure_rows(d),measure_rows(data()))
    def test_partial(self):
        d=data(); d['cells'][0]['partial']=True; self.assertEqual(analyze_rhythmic_assessment(d)['eligible'],0)
    def test_no_attacks(self):
        d=data(); d['rows']=[]; r=analyze_rhythmic_assessment(d); self.assertEqual(r['no_attacks'],1); self.assertIsNone(r['rows'][0]['features']['grid_entropy'])
    def test_preservation(self):
        d=data(); old=deepcopy(d); analyze_rhythmic_assessment(d); self.assertEqual(d,old)
    def test_unsupported(self):
        d=data(); d['unsupported_measures']=[2]; d['cells'].append(dict(d['cells'][0],bar_1=3,start='384',end='576')); r=analyze_rhythmic_assessment(d); self.assertEqual(r['total_measures'],3); self.assertEqual([x['region'] for x in r['rows']],[1,2])
    def test_policy(self):
        with self.assertRaises(ValueError): AssessmentPolicy(radius=0)
        with self.assertRaises(ValueError): AssessmentPolicy(floors=())
    def test_empty(self): self.assertEqual(analyze_rhythmic_assessment(dict(cells=[],rows=[],unsupported_measures=[]))['flagged'],0)
    def test_passage(self):
        rows=[dict(bar=i,meter='2/4',partial=False,attacks=1,features={k:1. for k in FLOORS}) for i in range(1,26)]
        for r in rows[11:13]: r['features'].update(attacks_per_beat=8.,mean_sounding_notes=8.)
        out=assess(rows); self.assertEqual([(p['start'],p['end']) for p in out['passages']],[(12,13)])
