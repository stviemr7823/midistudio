import unittest
from fractions import Fraction
from unittest.mock import patch

import numpy as np
from midi_studio.midi.models import NOTE_DTYPE
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.score.vertical import reconstruct_verticals
from midi_studio.score.harmony import classify_verticals
from midi_studio.score.harmonic_progressions import build_timelines
from midi_studio.score.measure_harmony import MeasureHarmonyEvaluator


def notes(rows):
    result = np.zeros(len(rows), dtype=NOTE_DTYPE)
    for i, row in enumerate(rows):
        for field, value in zip(('channel','pitch','start_tick','duration_ticks'), row):
            result[i][field] = value
    return result


def signature(r, a=None, b=None):
    return (r.start_tick if a is None else a, r.end_tick if b is None else b,
            r.state, r.root_pc, r.structure, r.pitch_classes)


class MeasureHarmonyTests(unittest.TestCase):
    def test_fractional_boundary_parity(self):
        data = notes([(0,60,0,12),(1,64,1,10),(2,67,2,7),
                      (0,65,9,3),(9,40,0,12),(0,72,4,0)])
        mapping = build_measure_map(3, 12, [(0, 1, 8)])
        reference = build_timelines(classify_verticals(reconstruct_verticals(data,mapping))).interpreted
        evaluator = MeasureHarmonyEvaluator(data,mapping)
        self.assertTrue(any(m.end_tick.denominator != 1 for m in mapping.measures))
        for i, m in enumerate(mapping.measures):
            expected = [signature(r,max(r.start_tick,m.start_tick),min(r.end_tick,m.end_tick))
                        for r in reference if r.start_tick < m.end_tick and r.end_tick > m.start_tick]
            result = evaluator.evaluate(i)
            self.assertEqual([signature(r) for r in result.runs],expected)
            for r in result.runs:
                for j in r.observation_indices:
                    self.assertLess(j,len(result.verticals))

    def test_sustain_doubling_and_percussion(self):
        data = notes([(0,60,0,3000),(1,60,100,2500),(9,40,0,3840),(0,72,1920,0)])
        evaluator = MeasureHarmonyEvaluator(data,build_measure_map(480,3840))
        v = evaluator.evaluate(1).verticals
        self.assertEqual(v[0].note_indices,(0,1))
        self.assertEqual(v[0].pitches,(60,60))
        self.assertEqual(v[-1].pitches,())

    def test_lazy_lru(self):
        evaluator = MeasureHarmonyEvaluator(notes([]),build_measure_map(480,5760),cache_capacity=2)
        with patch('midi_studio.score.measure_harmony.classify_verticals', wraps=classify_verticals) as classify:
            self.assertEqual(classify.call_count,0)
            a = evaluator.evaluate(0)
            evaluator.evaluate(1)
            self.assertIs(a,evaluator.evaluate(0))
            evaluator.evaluate(2)
            self.assertEqual(evaluator.cached_indices,(0,2))
            evaluator.evaluate(1)
            self.assertEqual(classify.call_count,4)
            evaluator.clear_cache()
            self.assertEqual(evaluator.cached_indices,())

    def test_empty_score(self):
        result = MeasureHarmonyEvaluator(notes([]),build_measure_map(480,0)).evaluate(0)
        self.assertEqual(result.runs,())

    def test_invalid_indices_and_capacity(self):
        mapping = build_measure_map(480,1920)
        evaluator = MeasureHarmonyEvaluator(notes([]),mapping)
        for i in (-1,1):
            with self.assertRaises(IndexError): evaluator.evaluate(i)
        with self.assertRaises(ValueError): MeasureHarmonyEvaluator(notes([]),mapping,cache_capacity=-1)

    def test_invalid_lifetime(self):
        with self.assertRaises(ValueError):
            MeasureHarmonyEvaluator(notes([(0,60,0,1921)]),build_measure_map(480,1920))

    def test_snapshot_and_no_cache(self):
        data = notes([(0,60,0,480)])
        evaluator = MeasureHarmonyEvaluator(data,build_measure_map(480,1920),cache_capacity=0)
        data[0]['pitch'] = 70
        self.assertEqual(evaluator.evaluate(0).verticals[0].pitches,(60,))
        self.assertEqual(evaluator.cached_indices,())

    def test_failure_not_cached(self):
        evaluator = MeasureHarmonyEvaluator(notes([(0,60,0,480),(0,64,0,480),(0,67,0,480)]),build_measure_map(480,480))
        with patch('midi_studio.score.harmony._load_library',side_effect=ImportError('test')):
            self.assertGreater(evaluator.evaluate(0).analysis.failed_observations,0)
            self.assertEqual(evaluator.cached_indices,())
