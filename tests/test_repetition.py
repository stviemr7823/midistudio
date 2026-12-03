import unittest
from fractions import Fraction
from types import SimpleNamespace
from midi_studio.score.sequences import SequenceEvent, MusicalSequence, SequenceKind
from midi_studio.score.repetition import *


def melody(pitches, start=0, step=10, duration=8):
    return tuple(SequenceEvent(start+i*step,start+i*step+duration,i,p) for i,p in enumerate(pitches))

class RepetitionTests(unittest.TestCase):
    def test_exact(self):
        a=melody([60,62,64]); b=melody([60,62,64],100)
        self.assertEqual(signature(Representation.MELODIC_COMBINED,a),signature(Representation.MELODIC_COMBINED,b))
    def test_transposition(self):
        a=melody([60,62,64]); b=melody([65,67,69])
        self.assertEqual(signature(Representation.RELATIVE_MELODIC_COMBINED,a)[0],signature(Representation.RELATIVE_MELODIC_COMBINED,b)[0])
        self.assertNotEqual(signature(Representation.MELODIC_COMBINED,a)[0],signature(Representation.MELODIC_COMBINED,b)[0])
    def test_articulation(self):
        a=melody([60,62,64]); b=melody([60,62,64],duration=3)
        self.assertEqual(signature(Representation.MELODIC_ONSETS,a),signature(Representation.MELODIC_ONSETS,b))
        self.assertNotEqual(signature(Representation.MELODIC_COMBINED,a),signature(Representation.MELODIC_COMBINED,b))
    def test_proportional_fraction(self):
        a=melody([60,62,64],step=Fraction(5,2),duration=1); b=melody([60,62,64],step=5,duration=1)
        x=signature(Representation.MELODIC_PROPORTIONAL_ONSETS,a); y=signature(Representation.MELODIC_PROPORTIONAL_ONSETS,b)
        self.assertEqual(x[0],y[0]); self.assertEqual(y[3]/x[3],2)
    def test_collection_global_transposition(self):
        def seq(sets):
            return tuple(SequenceEvent(i,i+1,i,pitch_classes=tuple(sorted(pc))) for i,pc in enumerate(sets))
        a=seq([(0,4,7),(5,9,0)]); b=seq([(2,6,9),(7,11,2)]); c=seq([(2,6,9),(9,1,4)])
        r=Representation.RELATIVE_VERTICAL_COLLECTION
        self.assertEqual(signature(r,a)[0],signature(r,b)[0]); self.assertNotEqual(signature(r,a)[0],signature(r,c)[0])
    def test_symmetric_shifts(self):
        a=(SequenceEvent(0,1,0,pitch_classes=(0,4,8)),)*2
        self.assertEqual(len(signature(Representation.RELATIVE_VERTICAL_COLLECTION,a)[2]),3)
    def test_index_and_attribution(self):
        a=MusicalSequence('a',SequenceKind.MONOPHONIC,0,melody([60,62,64]))
        b=MusicalSequence('b',SequenceKind.MONOPHONIC,1,melody([65,67,69],100))
        data=SimpleNamespace(monophonic=SimpleNamespace(sequences=(a,b)))
        result=index_repetition(data,Representation.RELATIVE_MELODIC_COMBINED,3)
        self.assertEqual(result.positions,2); self.assertEqual(len(result.groups),1)
        group=result.groups[0]; self.assertEqual(group.independent_count,2)
        self.assertEqual(pitch_displacements(*group.occurrences),(5,))
        self.assertEqual(group.occurrences[1].sequence,'b')
    def test_overlap_only(self):
        a=MusicalSequence('a',SequenceKind.MONOPHONIC,0,melody([60]*5))
        result=index_repetition(SimpleNamespace(monophonic=SimpleNamespace(sequences=(a,))),Representation.MELODIC_PITCH,4)
        self.assertEqual(result.groups[0].independent_count,1); self.assertTrue(result.groups[0].low_information)
    def test_bass_silence(self):
        events=(SequenceEvent(0,1,0),SequenceEvent(1,2,1,48),SequenceEvent(2,3,2,50))
        self.assertEqual(signature(Representation.RELATIVE_BASS_PITCH,events)[0],(None,0,2))
    def test_invalid_length(self):
        for value in (True,0,1,2.5):
            with self.assertRaises(ValueError): index_repetition(None,Representation.MELODIC_PITCH,value)
