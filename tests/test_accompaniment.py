import unittest
from types import SimpleNamespace as N
from midi_studio.score.accompaniment import accompaniment_patterns, tolerant_patterns, grouped_attacks
from midi_studio.engine.theory_report import accompaniment_lines

class AccompanimentTests(unittest.TestCase):
    def labels(self,cells):
        return {r['kind'] for r in tolerant_patterns([(i*120+(i%3)*3,tuple(p)) for i,p in enumerate(cells)])}
    def test_alberti(self):
        self.assertIn('Alberti bass',self.labels([(48,),(55,),(52,),(55,),(43,),(50,),(47,),(50,)]))
    def test_broken(self):
        self.assertIn('broken triad',self.labels([(60,),(64,),(67,),(62,),(65,),(69,)]))
    def test_chords(self):
        self.assertIn('repeated chords',self.labels([(60,64,67)]*2+[(62,65,69)]*2))
    def test_alternating(self):
        self.assertIn('alternating bass and chord',self.labels([(48,),(60,64,67),(43,),(59,62,67)]))
    def test_ostinato(self):
        self.assertIn('ostinato',self.labels([(48,),(48,),(55,),(48,)]*3))
    def test_negative(self):
        self.assertFalse(self.labels([(60,),(62,),(64,),(65,),(67,),(69,),(71,),(72,)]))
    def test_grouping(self):
        self.assertEqual(grouped_attacks([(0,60,100,0),(4,64,100,1),(8,67,100,2)],5),[(0,(60,64)),(8,(67,))])
    def test_sustained_and_report(self):
        notes=[dict(channel=0,start_tick=t,pitch=p,duration_ticks=d) for t,p,d in [(0,48,1440),(120,60,100),(240,64,100)]]
        data=accompaniment_patterns(N(notes=notes,ticks_per_beat=480),lambda t:t//960+1)
        self.assertEqual(data['counts']['sustained lower note'],1)
        self.assertEqual(data['examples'][0]['end_measure'],2)
        self.assertIn('C3 sustained beneath', ' '.join(accompaniment_lines(data,{})))
    def test_legacy_empty(self):
        self.assertEqual(accompaniment_lines(None,{}),[])
        self.assertIn('does not establish their absence',' '.join(accompaniment_lines({'examples':[]},{})))
