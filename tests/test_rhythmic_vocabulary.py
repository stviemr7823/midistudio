import unittest
from fractions import Fraction as F
from types import SimpleNamespace
from midi_studio.score.sequences import SequenceEvent, MusicalSequence, SequenceKind
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.score.rhythmic_vocabulary import analyze_vocabulary

def seq(starts, durations, channel=0, name='a'):
    return MusicalSequence(name,SequenceKind.MONOPHONIC,channel,tuple(SequenceEvent(a,a+d,i,60+i) for i,(a,d) in enumerate(zip(starts,durations))))
def run(*sequences, **kwargs):
    mp=kwargs.pop('mp',build_measure_map(192,3072,[(0,4,4)]))
    return analyze_vocabulary(SimpleNamespace(sequences=sequences),mp,**kwargs)
class VocabularyTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(run()['onset'].windows,0)
    def test_singleton_retained(self):
        r=run(seq([0,96,192,288],[32,32,32,160]))['articulated']
        self.assertEqual(r.groups[0].signature,((96,96,96),(32,32,32,160)))
        self.assertEqual(r.concentration,1)
    def test_articulation(self):
        r=run(seq([0,96,192,288],[32]*4),seq([768,864,960,1056],[64]*4,1,'b'))
        self.assertEqual(len(r['onset'].groups),1)
        self.assertEqual(len(r['articulated'].groups),2)
        self.assertEqual(r['articulated'].entropy_bits,1)
    def test_proportional(self):
        r=run(seq([0,48,96,192],[24]*4),seq([768,864,960,1152],[24]*4,1,'b'),modes=('proportional',))['proportional']
        self.assertEqual(r.groups[0].signature,(1,1,2))
        self.assertEqual([o.rhythm_scale for o in r.groups[0].occurrences],[48,96])
    def test_doubling(self):
        r=run(seq([0,96,192,288],[32]*4),seq([0,96,192,288],[32]*4,1,'b'))['onset'].groups[0]
        self.assertEqual((len(r.occurrences),r.distinct_starts,r.independent_count),(2,1,1))
    def test_compound(self):
        r=run(seq([96,192,288,384],[32]*4),mp=build_measure_map(192,576,[(0,6,8)]))['onset'].groups[0].occurrences[0]
        self.assertEqual((r.denominator_position,r.grouped_beat_1,r.grouped_phase),(1,1,F(1,3)))
    def test_irregular(self):
        r=run(seq([96,192,288,384],[32]*4),mp=build_measure_map(192,480,[(0,5,8)]))['onset'].groups[0].occurrences[0]
        self.assertIsNone(r.grouped_phase)
    def test_fractional(self):
        r=run(seq([F(1,2),F(3,2),F(5,2),F(9,2)],[F(1,4)]*4),modes=('proportional',))['proportional'].groups[0]
        self.assertEqual(r.signature,(1,1,2))
    def test_attribution(self):
        r=run(seq([0,96,192,288,384],[32]*5))['onset'].groups[0]
        self.assertEqual([o.source_indices for o in r.occurrences],[(0,1,2,3),(1,2,3,4)])
    def test_invalid(self):
        for kwargs in ({'length':1},{'top_n':0},{'modes':('unknown',)}):
            with self.assertRaises(ValueError): run(**kwargs)
    def test_boundary(self):
        r=run(seq([768,864,960,1056],[32]*4))['onset'].groups[0].occurrences[0]
        self.assertEqual((r.bar_1,r.denominator_position),(2,0))
