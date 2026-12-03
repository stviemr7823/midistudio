import unittest
from copy import deepcopy
from midi_studio.score.musical_characteristics import weighted_median,tempo,activity,merge,sectional_relationships

def row(n=3,d=4):
    return {'measure':{'numerator':n,'denominator':d,'start_tick':0,'end_tick':192},'tempo_segments':[{'ticks':192,'tempo_us':500000}]}
class CharacterTests(unittest.TestCase):
    def test_weighted_median(self): self.assertEqual(weighted_median([(100,1),(200,3)]),200)
    def test_empty_median(self): self.assertRaises(ValueError,weighted_median,[])
    def test_compound(self): self.assertEqual(tempo([row(6,8)])['6/8']['grouped_bpm'],80)
    def test_irregular(self): self.assertIsNone(tempo([row(5,8)])['5/8']['grouped_bpm'])
    def test_tempo_coverage(self):
        r=row();r['tempo_segments'][0]['ticks']=1;self.assertRaises(ValueError,tempo,[r])
    def test_activity(self):
        g={'cells':[dict(partial=False,bar_1=1,position=i,meter='3/4') for i in range(1,4)],'rows':[dict(cell=i,channel=0,onsets=2,bass_attacks=int(i==0),velocity_sum=120,phases={'0':2}) for i in range(3)]}
        self.assertEqual(activity(g)['triple_proxy']['bars'],[1])
        before=deepcopy(g);activity(g);self.assertEqual(g,before)
    def test_percussion(self):
        g={'cells':[dict(partial=False,bar_1=1,position=1,meter='2/4')],'rows':[dict(cell=0,channel=9,onsets=3,bass_attacks=0,velocity_sum=120,phases={'0':3})]};self.assertEqual(activity(g)['cells'][0]['attacks'],0)
    def test_merge(self): self.assertEqual(merge([(0,2),(2,3),(5,6)]),[(0,3),(5,6)])
    def test_empty_sections(self): self.assertEqual(sectional_relationships([],[]),[])
    def test_adjacent(self):
        rows=[{'measure':dict(start_tick=i*192,end_tick=(i+1)*192,bar_1=i+1,partial=False)} for i in range(16)]
        r=dict(source_start=0,source_end=1536,target_start=1536,target_end=3072,shift=0)
        self.assertEqual(sectional_relationships(rows,[r])[0]['kind'],'near_adjacent')

