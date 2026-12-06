import unittest
from test_attack_representation import make
from midi_studio.score.attack_representation import build_attack_representation
from midi_studio.score.motivic_relationships import analyze_motivic_relationships


def phrase(ch,start=0,shift=0):
    return [(ch,p+shift,start+i*60,20) for i,p in enumerate((60,60,60,56))]


def run(rows):
    n,m=make(rows)
    return analyze_motivic_relationships(build_attack_representation(n,m))


class RelationshipsTests(unittest.TestCase):
    def test_unison(self):
        self.assertEqual(dict(run(phrase(0)+phrase(1,2)).counts),{'unison_doubling':1})
    def test_octave(self):
        self.assertEqual(dict(run(phrase(0)+phrase(1,0,12)).counts),{'octave_doubling':1})
    def test_overlap(self):
        self.assertEqual(dict(run(phrase(0)+phrase(1,60,2)).counts),{'overlapping_related_entry':1})
    def test_successive(self):
        self.assertEqual(dict(run(phrase(0)+phrase(1,240,2)).counts),{'successive_related_entry':1})
    def test_simultaneous_non_octave(self):
        self.assertFalse(run(phrase(0)+phrase(1,0,2)).counts)
    def test_horizon(self):
        self.assertFalse(run(phrase(0)+phrase(1,600,2)).counts)
    def test_late_retention(self):
        rows=sum((phrase(0,j*1200)+phrase(1,j*1200,12) for j in range(20)),[])
        r=run(rows)
        self.assertEqual(dict(r.counts)['octave_doubling'],20)
        self.assertEqual(len(r.examples),8)
    def test_empty(self):
        self.assertFalse(run([]).counts)
