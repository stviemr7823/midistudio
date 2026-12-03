import unittest
from copy import deepcopy
from types import SimpleNamespace
from midi_studio.score.structural_organization import analyze_organization,recurrence_regions

def rows(n=40):
    return [dict(measure=dict(bar_1=i+1,start_tick=i*192,end_tick=(i+1)*192,numerator=1,denominator=4)) for i in range(n)]
def fixture():
    r=rows(); rel=SimpleNamespace(displacement_ticks=3840,pitch_class_shift=0,converging_coverage=((0,3840),)); regions=recurrence_regions(r,{'exact':SimpleNamespace(relationships=(rel,))}); scales={'2':{'records':[dict(bar_1=i,tick=(i-1)*192,qualifying_families=['rhythm','texture','harmony'] if i in (5,25) else []) for i in range(3,40)]}};return r,scales,regions
class OrganizationTests(unittest.TestCase):
    def test_regions(self):
        r,s,g=fixture();self.assertEqual(g[0]['target_bar'],21)
    def test_pair(self):
        r,s,g=fixture();a=analyze_organization(r,s,g);self.assertTrue(any(p['both_convergent'] and p['contained_references'] for p in a['recurrence']['pairs']['2']))
    def test_nesting(self):
        r,s,g=fixture();l=analyze_organization(r,s,g)['hierarchy']['levels'];self.assertTrue(set(l[0]['cuts'])<=set(l[1]['cuts'])<=set(l[2]['cuts']))
    def test_coverage(self):
        r,s,g=fixture();self.assertEqual(analyze_organization(r,s,g)['hierarchy']['levels'][-1]['cuts'][-1],41)
    def test_empty_regions(self):
        r,s,g=fixture();self.assertEqual(analyze_organization(r,s,[])['recurrence']['pairs']['2'],[])
    def test_invalid_region(self):
        r,s,g=fixture();g[0]['target_end']='9000';self.assertRaises(ValueError,analyze_organization,r,s,g)
    def test_gap(self):
        r,s,g=fixture();r[1]['measure']['start_tick']=193;self.assertRaises(ValueError,analyze_organization,r,s,g)
    def test_preservation(self):
        args=fixture();before=deepcopy(args);analyze_organization(*args);self.assertEqual(args,before)

