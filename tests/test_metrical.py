import unittest
from fractions import Fraction as F
import numpy as np
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.score.metrical import analyze_meter, grouping, grid_kind

def notes(*rows):
    return np.array(list(rows),dtype=[('channel','i4'),('pitch','i4'),('velocity','i4'),('start_tick','i8'),('duration_ticks','i8')])

class MeterTests(unittest.TestCase):
    def test_grouping(self):
        for n,d,g in [(2,2,(1,1)),(3,4,(1,1,1)),(4,4,(1,1,1,1)),(6,8,(3,3)),(9,8,(3,3,3)),(12,8,(3,3,3,3)),(5,8,None),(7,8,None)]:
            self.assertEqual(grouping(n,d),g)
    def test_grid(self):
        for phase,kind in [(0,'beat_start'),(F(1,4),'binary_grid'),(F(1,3),'thirds_grid'),(F(5,6),'mixed_binary_ternary_grid'),(F(1,5),'other_grid')]:
            self.assertEqual(grid_kind(F(phase)),kind)
    def test_compound(self):
        mp=build_measure_map(192,576,[(0,6,8)])
        ns=notes((0,48,80,0,576),(0,60,90,96,192),(0,62,70,288,96),(9,36,100,0,48))
        x=analyze_meter(ns,mp)
        self.assertEqual(len(x['denominator']['cells']),6)
        self.assertEqual(len(x['grouped']['cells']),2)
        r=x['grouped']['rows']
        self.assertEqual(sum(a['note_ticks'] for a in r),912)
        self.assertEqual(sum(a['bass_attacks'] for a in r),1)
        self.assertEqual(sum(a['carry_in'] for a in r),1)
        self.assertEqual(sorted(i for a in r for i in a['onset_note_indices']),list(range(4)))
    def test_fractional_partial(self):
        x=analyze_meter(notes((0,60,80,1,6)),build_measure_map(3,7,[(0,3,8)]))
        self.assertEqual(x['denominator']['cells'][0]['end'],F(3,2))
        self.assertTrue(x['denominator']['cells'][-1]['partial'])
        self.assertEqual(x['denominator']['accounted_note_ticks'],6)
    def test_empty(self):
        x=analyze_meter(notes(),build_measure_map(192,0))
        self.assertFalse(x['grouped']['cells'])
    def test_irregular(self):
        mp=build_measure_map(192,1248,[(0,5,8),(480,4,4)])
        x=analyze_meter(notes((0,60,80,384,192),(0,64,90,576,96)),mp)
        g=x['grouped']
        self.assertEqual(g['unsupported_measures'],[1])
        self.assertEqual(g['omitted_indices'],[0])
        self.assertEqual(g['omitted_note_ticks'],96)
        self.assertEqual(g['accounted_note_ticks'],192)
        self.assertEqual(x['denominator']['accounted_note_ticks'],288)
    def test_selective(self):
        x=analyze_meter(notes(),build_measure_map(192,768),perspectives=('measure',))
        self.assertEqual(list(x),['measure'])
    def test_bad_perspective(self):
        with self.assertRaises(ValueError):
            analyze_meter(notes(),build_measure_map(192,768),perspectives=('unknown',))
    def test_doubling(self):
        ns=notes((0,60,80,0,96),(0,64,100,0,96))
        x=analyze_meter(ns,build_measure_map(192,768))['grouped']['rows'][0]
        self.assertEqual(x['onsets'],2)
        self.assertEqual(x['distinct_onsets'],1)
        self.assertEqual(x['velocity_sum'],180)
        self.assertEqual(x['onset_positions'],[0])
    def test_terminal(self):
        x=analyze_meter(notes((0,60,80,768,0)),build_measure_map(192,768))
        self.assertEqual(x['measure']['omitted_indices'],[0])
        self.assertEqual(x['measure']['omitted_note_ticks'],0)
    def test_source_preserved(self):
        ns=notes((0,60,80,0,96)); before=ns.tobytes()
        analyze_meter(ns,build_measure_map(192,768))
        self.assertEqual(before,ns.tobytes())

