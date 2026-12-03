import unittest
from copy import deepcopy
from midi_studio.score.structural_boundaries import analyze_boundaries, boundary_inventory, relative, tv

def fixture():
    return [dict(measure=dict(bar_1=i+1,start_tick=i*192,end_tick=(i+1)*192,numerator=1,denominator=4,partial=False),channels={'0':{'note_ticks':192}},pitch_class_ticks=[192]+[0]*11,melodic_intervals={'0':4},rhythm=None,rhythm_assessment_eligible=False,derived=dict(pitched_attacks_per_quarter=1 if i<4 else 8,mean_pitched_polyphony=1,collection_starts_per_quarter=1,monophonic_attack_coverage=1,tempo_us_mean=500000),silent_ticks=0) for i in range(8)]
class BoundaryTests(unittest.TestCase):
    def test_relative(self): self.assertEqual(relative(0,0),0); self.assertAlmostEqual(relative(1,2),1/3)
    def test_tv(self): self.assertEqual(tv({'a':1},{'b':1}),1); self.assertIsNone(tv({}, {'b':1}))
    def test_coordinates(self): self.assertEqual([r['bar_1'] for r in analyze_boundaries(fixture(),scales=(2,))['2']['records']],[3,4,5,6,7])
    def test_single_family(self):
        a=analyze_boundaries(fixture(),scales=(2,)); self.assertEqual(a['2']['candidate_bars'],[]); self.assertIn(5,[r['bar_1'] for r in boundary_inventory(a)])
    def test_policy(self): self.assertIn(5,analyze_boundaries(fixture(),scales=(2,),minimum_families=1)['2']['candidate_bars'])
    def test_partial(self):
        f=fixture(); f[3]['measure']['partial']=True; self.assertEqual([r['bar_1'] for r in analyze_boundaries(f,scales=(2,))['2']['records']],[7])
    def test_missing(self):
        f=fixture(); [r.update(melodic_intervals={}) for r in f]; self.assertIsNone(analyze_boundaries(f,scales=(2,))['2']['records'][0]['distances']['melody'])
    def test_gap(self):
        f=fixture(); f[1]['measure']['start_tick']+=1
        with self.assertRaises(ValueError): analyze_boundaries(f)
    def test_invalid(self):
        with self.assertRaises(ValueError): analyze_boundaries(fixture(),scales=(0,))
    def test_preservation(self):
        f=fixture(); before=deepcopy(f); analyze_boundaries(f); self.assertEqual(f,before)

