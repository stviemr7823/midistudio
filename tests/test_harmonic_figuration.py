import unittest
from test_attack_representation import make
from midi_studio.score.attack_representation import build_attack_representation
from midi_studio.score.harmonic_figuration import analyze_bass, analyze_figuration


def rep(rows):
    return build_attack_representation(*make(rows))


class FigurationTests(unittest.TestCase):
    def test_cyclic_minor(self):
        r=rep([(0,p,i*60,50) for i,p in enumerate([68,73,76]*3)])
        v=analyze_figuration(r); self.assertEqual(v['count'],1)
        self.assertEqual((v['examples'][0].root_pc,v['examples'][0].quality,v['examples'][0].cycles),(1,'minor',3))
    def test_not_triad(self):
        self.assertEqual(analyze_figuration(rep([(0,p,i*60,50) for i,p in enumerate([60,61,62]*2)]))['count'],0)
    def test_gap(self):
        self.assertEqual(analyze_figuration(rep([(0,p,i*60+(300 if i>=3 else 0),50) for i,p in enumerate([60,64,67]*2)]))['count'],0)
    def test_retention(self):
        r=rep([(0,p,i*60,50) for i,p in enumerate([60,64,67]*2)])
        self.assertEqual(analyze_figuration(r,max_examples=0),{'count':1,'qualities':{'major':1},'examples':()})
    def test_bass(self):
        r=rep([(0,44,0,480),(0,56,0,480),(0,64,0,120),(0,65,120,120)])
        s=analyze_bass(r)['examples'][0]
        self.assertEqual((s.pitch,s.start_tick,s.end_tick),(44,0,480))
        self.assertEqual(s.upper_collections,((4,),(5,)))
    def test_lower_interrupts(self):
        r=rep([(0,44,0,480),(0,40,200,80)])
        self.assertEqual(analyze_bass(r)['count'],0)
    def test_gap_not_bridged(self):
        r=rep([(0,44,0,120),(0,44,121,120)])
        self.assertEqual(analyze_bass(r)['count'],0)
    def test_contiguous_reattack(self):
        r=rep([(0,44,0,120),(0,44,120,120)])
        self.assertEqual(analyze_bass(r)['examples'][0].note_ids,(0,1))
