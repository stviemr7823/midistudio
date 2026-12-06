import unittest
from test_attack_representation import make
from test_motivic_relationships import phrase
from midi_studio.score.attack_representation import build_attack_representation
from midi_studio.score.motivic_qualification import qualify_motives


def run(rows):
    n,m=make(rows)
    return qualify_motives(build_attack_representation(n,m))


class QualificationTests(unittest.TestCase):
    def test_six_parts(self):
        r=run(sum((phrase(c,0,12*(c%2)) for c in range(6)),[]))
        self.assertEqual(dict(r.counts)['doubled_appearances'],1)
        self.assertEqual(dict(r.counts)['candidate_appearances'],1)
        self.assertEqual(r.appearances[0].channels,tuple(range(6)))
    def test_variation(self):
        rows=phrase(0)+[(1,p,240+i*60,20) for i,p in enumerate((62,62,62,59))]
        r=run(rows)
        self.assertEqual(dict(r.counts)['intervallic_variation_pairs'],1)
    def test_no_direction_change(self):
        rows=phrase(0)+[(1,p,240+i*60,20) for i,p in enumerate((62,62,62,65))]
        self.assertNotIn('intervallic_variation_pairs',dict(run(rows).counts))
    def test_staccato(self):
        self.assertEqual(dict(run(phrase(0)).counts)['staccato_appearances'],1)
    def test_not_staccato(self):
        rows=[(c,p,t,45) for c,p,t,d in phrase(0)]
        self.assertNotIn('staccato_appearances',dict(run(rows).counts))
    def test_empty(self):
        self.assertFalse(run([]).counts)
    def test_retention(self):
        r=run(sum((phrase(0,j*1200)+phrase(1,j*1200,12) for j in range(20)),[]))
        self.assertEqual(dict(r.counts)['doubled_appearances'],20)
        self.assertEqual(sum(len(x.channels)>1 for x in r.appearances),8)
    def test_non_octave(self):
        self.assertNotIn('doubled_appearances',dict(run(phrase(0)+phrase(1,0,2)).counts))
