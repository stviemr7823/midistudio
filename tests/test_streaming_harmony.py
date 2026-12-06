import unittest
from unittest.mock import patch
from fractions import Fraction
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.score.harmony import HarmonicInterpretation, HarmonyStatus, classify_verticals
from midi_studio.ui.staff_geometry import build_staff_geometry
from midi_studio.ui.streaming_harmony import StreamingHarmony
from test_staff_geometry import notes


class StreamingHarmonyTests(unittest.TestCase):
    def setUp(self):
        self.mapping = build_measure_map(100, 4000)
        self.geometry = build_staff_geometry(notes(
            (0,60,0,1000,80),(1,64,0,100,80),(2,67,0,100,80),
            (1,65,100,500,80),(2,69,100,500,80),
            (9,36,0,1000,80),(0,60,100,50,80),
            (0,70,200,0,80),(0,71,0,1000,0)))
        self.stream = StreamingHarmony(self.geometry,self.mapping)
        # Exercise real classification orchestration without requiring music21.
        self.loader = patch('midi_studio.score.harmony._load_library', return_value=('test',object()))
        self.classifier = patch('midi_studio.score.harmony._classify', side_effect=lambda p,f: HarmonicInterpretation(p,'test','major',0,p[0]%12,0,''))
        self.loader.start(); self.classifier.start()
        self.addCleanup(self.loader.stop); self.addCleanup(self.classifier.stop)

    def test_lazy_and_bounded(self):
        with patch('midi_studio.ui.streaming_harmony.classify_verticals', wraps=classify_verticals) as c:
            self.assertEqual(self.stream.cached_indices,())
            self.assertEqual(c.call_count,0)
            self.stream.advance(0); self.assertEqual(c.call_count,2)
            self.stream.advance(99); self.assertEqual(c.call_count,2)
            self.stream.advance(400); self.assertEqual(c.call_count,3)
            self.assertEqual(self.stream.cached_indices,(1,2))
            self.stream.advance(3200); self.assertEqual(self.stream.cached_indices,(8,9))
            self.stream.advance(0); self.assertEqual(self.stream.cached_indices,(0,1))

    def test_exact_boundaries_and_doublings(self):
        v=self.stream.advance(0).vertical
        self.assertEqual(v.pitches,(60,64,67))
        self.assertEqual(self.stream.advance(99).vertical.pitches,(60,64,67))
        self.assertEqual(self.stream.advance(100).vertical.pitches,(60,65,69))
        self.assertEqual(self.stream.advance(150).vertical.start_tick,100)
        self.assertEqual(self.stream.advance(200).vertical.pitches,(60,65,69))
        self.assertEqual(self.stream.advance(400).vertical.pitches,(60,65,69))
        self.assertEqual(self.stream.advance(600).vertical.pitches,(60,))

    def test_silence_and_terminal(self):
        self.assertEqual(self.stream.advance(1000).status,HarmonyStatus.SILENT)
        self.assertIsNone(self.stream.advance(4000))
        self.assertEqual(self.stream.cached_indices,())
        self.assertIsNone(self.stream.advance(-1))
        self.assertIsNone(StreamingHarmony(self.geometry,build_measure_map(100,0)).advance(0))

    def test_mixed_fractional_meter(self):
        mapping=build_measure_map(101,1000,[(0,3,8),(200,5,8)])
        stream=StreamingHarmony(self.geometry,mapping)
        self.assertEqual(stream.advance(Fraction(303,2)).vertical.start_tick,Fraction(303,2))
        self.assertEqual(stream.advance(200).vertical.start_tick,200)
        self.assertEqual(stream.cached_indices,(2,3))

    def test_coarse_grid_and_reuse(self):
        geometry = build_staff_geometry(notes(
            (0,48,0,800,80), (1,60,0,800,80),
            (2,64,0,800,80), (3,67,0,800,80),
            (4,61,25,20,80)))
        stream = StreamingHarmony(geometry, build_measure_map(100,800))
        with patch('midi_studio.ui.streaming_harmony.classify_verticals', wraps=classify_verticals) as c:
            self.assertEqual(stream.advance(30).vertical.pitches,(48,64,67))
            self.assertEqual(stream.advance(99).vertical.start_tick,0)
            self.assertEqual(c.call_count,1)
            self.assertEqual(sum(len(b.observations) for b in stream._buffers.values()),8)
        for n,d,count in [(2,4,2),(3,4,3),(4,4,4),(6,8,2),(9,8,3),(12,8,4),(5,4,3),(7,8,3)]:
            stream = StreamingHarmony(geometry,build_measure_map(100,2000,[(0,n,d)]))
            stream.advance(0)
            self.assertEqual(len(stream._buffers[0].observations),count)

    def test_clear(self):
        self.stream.advance(0); self.stream.clear()
        self.assertEqual(self.stream.cached_indices,())
        self.assertEqual(self.stream.advance(0).status,HarmonyStatus.CLASSIFIED)
