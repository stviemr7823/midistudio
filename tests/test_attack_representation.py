import unittest
from fractions import Fraction
import numpy as np
from midi_studio.midi.models import NOTE_DTYPE
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.score.attack_representation import build_attack_representation


def make(rows, ppqn=120, meters=()):
    notes=np.zeros(len(rows),dtype=NOTE_DTYPE)
    for i,(ch,p,t,d) in enumerate(rows):
        notes[i]['channel']=ch; notes[i]['pitch']=p
        notes[i]['start_tick']=t; notes[i]['duration_ticks']=d
        notes[i]['velocity']=80
    return notes,build_measure_map(ppqn,max((t+d for ch,p,t,d in rows),default=0),meters)


class AttackRepresentationTests(unittest.TestCase):
    def test_identity_duplicates_and_exclusions(self):
        n,m=make([(0,60,0,20),(0,60,0,20),(9,40,0,20),(0,62,30,0),(1,64,0,10)])
        r=build_attack_representation(n,m)
        self.assertEqual(r.excluded_indices,(2,3))
        self.assertEqual([c.channel for c in r.channels],[0,1])
        for attr in ('exact','approximate'):
            ids=[x.source_index for c in r.channels for g in getattr(c,attr) for x in g.notes]
            self.assertEqual(sorted(ids),[0,1,4])

    def test_anchor_not_chained(self):
        n,m=make([(0,60,0,20),(0,62,6,20),(0,64,12,20)])
        r=build_attack_representation(n,m)
        self.assertEqual(r.tolerance_ticks,Fraction(36,5))
        self.assertEqual([len(g.notes) for g in r.channels[0].approximate],[2,1])
        self.assertEqual(len(r.channels[0].exact),3)

    def test_barline_preserved(self):
        n,m=make([(0,60,478,20),(0,62,482,20)])
        c=build_attack_representation(n,m).channels[0]
        self.assertEqual(len(c.approximate),2)
        self.assertTrue(c.approximate_spacing[0].crosses_barline)

    def test_spacing_distinct_from_duration(self):
        n,m=make([(0,67,0,32),(0,67,96,32),(0,67,192,32)],192)
        c=build_attack_representation(n,m).channels[0]
        self.assertEqual(c.exact_spacing[0].note_value,'eighth note')
        self.assertEqual(c.exact[0].notes[0].duration_ticks,32)

    def test_approximate_triplet(self):
        n,m=make([(0,60,0,20),(0,64,41,20),(0,67,80,20)])
        c=build_attack_representation(n,m).channels[0]
        self.assertIsNone(c.exact_spacing[0].note_value)
        self.assertEqual(c.approximate_spacing[0].note_value,'approximately eighth note triplet')

    def test_input_unchanged(self):
        n,m=make([(0,60,30,20),(0,62,0,20)])
        saved=n.copy(); r=build_attack_representation(n,m)
        np.testing.assert_array_equal(n,saved)
        self.assertEqual(r,build_attack_representation(n,m))
        self.assertEqual(r.channels[0].exact[0].notes[0].source_index,1)

    def test_invalid_policy(self):
        n,m=make([(0,60,0,10)])
        with self.assertRaises(ValueError): build_attack_representation(n,m,group_tolerance=.2)
        with self.assertRaises(ValueError): build_attack_representation(n,m,value_tolerance=-1)

    def test_empty(self):
        n,m=make([]); self.assertEqual(build_attack_representation(n,m).channels,())
