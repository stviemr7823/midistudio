import unittest
from fractions import Fraction as F
from midi_studio.score.rhythmic_devices import strength,sync_event,hemiola,grid_pair,analyze_devices
from midi_studio.score.sequences import SequenceEvent,MusicalSequence,SequenceKind
from midi_studio.midi.measure_map import build_measure_map
from types import SimpleNamespace

def layout():
    return [dict(a=F(i*192),b=F((i+1)*192),nom=F(192),pos=i%3+1,meter='3/4',partial=False) for i in range(6)]
def sync(s,e,c): return sync_event(F(s),F(e),c,[x['a'] for x in c])
class DeviceTests(unittest.TestCase):
    def test_cross(self): self.assertEqual(sync(480,600,layout()),[576])
    def test_exact_end(self): self.assertEqual(sync(480,576,layout()),[])
    def test_downbeat(self): self.assertEqual(sync(0,500,layout()),[])
    def test_gap(self): self.assertEqual(sync(480,900,layout()[:3]+layout()[4:]),[])
    def test_partial(self):
        c=layout(); c[3]['partial']=True
        self.assertEqual(sync(480,900,c),[])
    def test_meter_change(self):
        c=layout(); c[3]['meter']='4/4'
        self.assertEqual(sync(480,900,c),[])
    def test_hemiola(self):
        self.assertTrue(hemiola({0,2,4})); self.assertFalse(hemiola({0,2,3,4}))
    def test_contrast(self):
        self.assertEqual(grid_pair([dict(channel=0,grid={'binary_grid':2}),dict(channel=1,grid={'thirds_grid':2})]),([0],[1],[]))
    def test_mixed(self): self.assertEqual(grid_pair([dict(channel=0,grid={'binary_grid':1,'thirds_grid':1})]),([],[],[0]))
    def test_fractional(self): self.assertEqual(sync(F(1151,2),577,layout()),[576])
    def test_empty(self):
        r=analyze_devices(SimpleNamespace(sequences=()),build_measure_map(192,576,[(0,3,4)]),dict(cells=[],rows=[]))
        self.assertEqual(r['sync'],[]); self.assertEqual(r['contrast'],[])
