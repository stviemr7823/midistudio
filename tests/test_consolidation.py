import unittest
from fractions import Fraction as F
from midi_studio.score.repetition import Occurrence, RepetitionGroup, RepetitionIndex, Representation
from midi_studio.score.consolidation import consolidate, union, intersection

def idx(rep, starts=(0,100), span=10, anchors=None, shifts=None, low=False, sig=((60,0),(62,5))):
    occ=tuple(Occurrence('x',0,i,2,t,t+span,i,i+1,None if anchors is None else anchors[i],() if shifts is None else shifts[i]) for i,t in enumerate(starts))
    return RepetitionIndex(Representation(rep),2,(),len(occ),1,0,(RepetitionGroup(sig,occ,2,low),))

class Tests(unittest.TestCase):
    def test_union(self): self.assertEqual(union(((0,3),(2,5),(6,8))),((0,5),(6,8)))
    def test_intersection(self): self.assertEqual(intersection(((0,4),(6,8)),((2,7),)),((2,4),(6,7)))
    def test_convergence(self):
        r=consolidate((idx('melodic_combined'),idx('vertical_collection_timed',starts=(2,102)))).relationships[0]
        self.assertEqual(r.converging_coverage,((2,10),)); self.assertEqual(r.target_coverage,((100,112),))
    def test_signed(self):
        r=consolidate((idx('relative_melodic_combined',anchors=(65,62)),)).relationships[0]
        self.assertEqual(r.pitch_class_shift,9); self.assertEqual(r.matches[0].signed_shift,-3)
    def test_symmetry(self):
        r=consolidate((idx('relative_vertical_collection_timed',shifts=((0,6),(1,7))),))
        self.assertEqual({x.pitch_class_shift for x in r.relationships},{5,11})
        self.assertTrue(all(x.matches[0].ambiguous_shift for x in r.relationships))
    def test_onsets(self):
        r=consolidate((idx('melodic_onsets'),idx('vertical_collection_timed'))).relationships
        self.assertEqual(len(r),2); self.assertEqual(r[0].source_coverage,((0,5),)); self.assertFalse(r[0].converging_coverage)
    def test_unsupported(self):
        r=consolidate((idx('melodic_pitch'),idx('melodic_proportional_onsets')))
        self.assertEqual(r.unsupported_indexes,(0,1)); self.assertFalse(r.relationships)
    def test_budget(self):
        r=consolidate((idx('melodic_combined',starts=(0,100,200)),),pair_budget=2)
        self.assertFalse(r.complete); self.assertEqual(r.skipped_groups,((0,0,3),)); self.assertEqual(r.pairs_examined,0)
    def test_low(self): self.assertEqual(consolidate((idx('melodic_combined',low=True),)).low_information_groups,1)
    def test_overlap(self): self.assertEqual(consolidate((idx('melodic_combined',starts=(0,5)),)).overlapping_pairs,1)
    def test_fraction(self):
        r=consolidate((idx('melodic_combined',starts=(F(1,2),F(201,2))),)).relationships[0]
        self.assertEqual(r.source_coverage,((F(1,2),F(21,2)),))
    def test_rhythm_unknown(self): self.assertIsNone(consolidate((idx('melodic_rhythm'),)).relationships[0].pitch_class_shift)

