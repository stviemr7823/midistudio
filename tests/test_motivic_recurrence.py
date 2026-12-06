import unittest
from test_attack_representation import make
from midi_studio.score.attack_representation import build_attack_representation
from midi_studio.score.motivic_recurrence import analyze_motivic_recurrence


def run(rows):
    n,m=make(rows)
    return analyze_motivic_recurrence(build_attack_representation(n,m))


def phrase(count=3, chord=False, duration=20):
    rows=[]
    for j in range(count):
        for i,p in enumerate((60,60,60,56)):
            t=j*480+i*60+(i%2)*(j%3)
            rows.append((0,p+j,t,duration))
            if chord: rows.append((0,p+j-12,t,duration))
    return rows


class MotiveTests(unittest.TestCase):
    def test_transposed_tolerant(self):
        p=next(p for p in run(phrase()).patterns if p.intervals==(0,0,-4))
        self.assertEqual(p.independent_count,3)
        self.assertEqual(p.view,'single_attack')
        self.assertEqual(p.examples[1].pitches,(61,61,61,57))
        self.assertEqual(p.examples[0].detached,(True,True,True))
    def test_chord_outline(self):
        r=run(phrase(chord=True))
        self.assertEqual({p.view for p in r.patterns},{'upper_outline','lower_outline'})
    def test_two_insufficient(self):
        self.assertFalse(run(phrase(2)).patterns)
    def test_overlap_excluded(self):
        self.assertFalse(run(phrase(duration=90)).patterns)
    def test_bounded_examples(self):
        p=next(p for p in run(phrase(20)).patterns if p.intervals==(0,0,-4))
        self.assertEqual(p.independent_count,20)
        self.assertEqual(len(p.examples),8)
    def test_constant_pitch(self):
        self.assertFalse(run([(0,60,i*60,20) for i in range(24)]).patterns)
    def test_empty(self):
        self.assertFalse(run([]).patterns)
    def test_channel_isolation(self):
        rows=[(j,p,t,d) for j,(ch,p,t,d) in enumerate(phrase())]
        self.assertFalse(run(rows).patterns)
