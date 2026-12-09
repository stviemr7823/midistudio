import unittest
from fractions import Fraction as F
from types import SimpleNamespace
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.midi.models import KeySig
from midi_studio.score.notation_snapshot import extract_harmonic_snapshot as snap

def doc(rows=(),total=3840,meter=(),keys=()):
    return SimpleNamespace(ticks_per_beat=480,measure_map=build_measure_map(480,total,meter),key_signatures=keys,notes=[dict(channel=c,start_tick=a,duration_ticks=d,pitch=p) for c,a,d,p in rows])

def pitches(x):
    return [[p.midi_pitch for m in s.measures for e in m.events for p in e.pitches] for s in x.staves]

class SnapshotTests(unittest.TestCase):
    def test_doublings_register_percussion(self):
        x=snap(doc([(0,0,480,48),(1,0,480,60),(2,0,480,60),(0,0,480,64),(9,0,480,67)]),measure=1)
        self.assertEqual(pitches(x),[[60,64],[48]])
        self.assertTrue(x.grand_staff and x.harmonic_snapshot)
    def test_boundary(self):
        d=doc([(0,0,480,60),(0,480,480,62),(0,480,0,70)])
        self.assertEqual(pitches(snap(d,measure=1,beat=2)),[[62],[]])
    def test_cross_bar(self):
        self.assertEqual(pitches(snap(doc([(0,1800,300,55)]),measure=2)),[[],[55]])
    def test_filter(self):
        d=doc([(0,0,480,60),(1,0,480,64)])
        self.assertEqual(pitches(snap(d,measure=1,channels=[1])),[[64],[]])
    def test_silence(self):
        self.assertEqual(pitches(snap(doc(),measure=1)),[[],[]])
    def test_fractional_beat(self):
        d=doc([(0,240,120,60)],meter=[(0,6,8)])
        self.assertEqual(pitches(snap(d,measure=1,beat=F(2))),[[60],[]])
        self.assertEqual(pitches(snap(d,measure=1,beat=F(5,2))),[[],[]])
    def test_key_at_position(self):
        d=doc([(0,0,960,70)],keys=[KeySig(0,0,'C'),KeySig(480,0,'Bb')])
        x=snap(d,measure=1,beat=2)
        self.assertEqual(x.staves[0].measures[0].key_signature,-2)
        self.assertEqual(x.staves[0].measures[0].events[0].pitches[0].step,'B')
    def test_prevailing_key_override(self):
        d=doc([(0,0,480,61)],keys=[KeySig(0,0,'Db')])
        x=snap(d,measure=1,prevailing_key='C#m')
        self.assertEqual(pitches(x),[[61],[]])
        self.assertEqual(x.staves[0].measures[0].key_signature,4)
        self.assertEqual(x.staves[0].measures[0].events[0].pitches[0].step,'C')
        with self.assertRaises(ValueError): snap(d,measure=1,prevailing_key='invalid')
    def test_partial_and_invalid(self):
        d=doc(total=600)
        snap(d,measure=1,beat=2)
        for kwargs in [dict(measure=1,beat=3),dict(measure=0),dict(measure=1,channels=[9])]:
            with self.assertRaises(ValueError): snap(d,**kwargs)
