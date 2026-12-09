import unittest
from types import SimpleNamespace
from fractions import Fraction as F
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.midi.models import KeySig
from midi_studio.score.notation_extract import extract_notation, UnsupportedPassage, spell

def doc(rows, total=1920, keys=()):
    return SimpleNamespace(ticks_per_beat=480,measure_map=build_measure_map(480,total),
        notes=[dict(channel=c,start_tick=a,duration_ticks=d,pitch=p) for c,a,d,p in rows],key_signatures=keys)

def run(d): return extract_notation(d,channel=0,start_measure=1,end_measure=1).staves[0].measures[0]

class ExtractTests(unittest.TestCase):
    def test_chord_and_rests(self):
        m=run(doc([(0,240,240,60),(0,240,240,64),(1,0,480,72)]))
        self.assertEqual([(e.onset,e.duration) for e in m.events],[(F(0),F(1,2)),(F(1,2),F(1,2)),(F(1),F(3))])
        self.assertEqual([p.midi_pitch for p in m.events[1].pitches],[60,64])
    def test_short_rest_grid(self):
        m=run(doc([(0,30,480,60)]))
        self.assertEqual(m.events[0].duration,F(1,16))
        self.assertTrue(m.events[0].is_rest)
        self.assertFalse(m.events[0].dotted)
        self.assertEqual(sum(e.duration for e in m.events),F(4))
        self.assertEqual(m.events[1].onset,F(1,16))
    def test_short_pitched_note_still_rejected(self):
        with self.assertRaisesRegex(UnsupportedPassage,'Unsupported duration'):
            run(doc([(0,0,30,60)]))
    def test_overlap(self):
        with self.assertRaisesRegex(UnsupportedPassage,'overlapping'): run(doc([(0,0,480,60),(0,240,480,64)]))
    def test_cross_bar(self):
        with self.assertRaisesRegex(UnsupportedPassage,'Cross-bar'): run(doc([(0,1440,960,60)],3840))
    def test_partial(self):
        with self.assertRaisesRegex(UnsupportedPassage,'Partial'): run(doc([(0,0,480,60)],480))
    def test_key(self):
        m=run(doc([(0,0,480,70)],keys=[KeySig(0,0,'Bb')]))
        self.assertEqual(m.key_signature,-2); self.assertEqual(m.events[0].pitches[0].step,'B')
    def test_pitch_roundtrip(self):
        for p in range(128):
            for k in range(-7,8): self.assertEqual(spell(p,k).midi_pitch,p)
    def test_quantize(self):
        m=run(doc([(0,4,476,60)])); self.assertEqual(m.events[0].duration,F(1))
    def test_triplet_reject(self):
        with self.assertRaises(UnsupportedPassage): run(doc([(0,0,160,60)]))
    def test_empty(self):
        with self.assertRaisesRegex(UnsupportedPassage,'No pitched'): run(doc([]))
    def test_duplicate(self):
        with self.assertRaisesRegex(UnsupportedPassage,'Duplicate'): run(doc([(0,0,480,60)]*2))

    def test_inferred_detached(self):
        d=doc([(0,1200,60,67),(0,1440,60,67),(0,1680,60,67)])
        m=extract_notation(d,channel=0,start_measure=1,end_measure=1,rhythmic=True).staves[0].measures[0]
        self.assertEqual([e.duration for e in m.events if not e.is_rest],[F(1,2),F(1,2),F(1,2)])
    def test_inferred_half_at_bar_end(self):
        d=doc([(0,960,840,63)])
        m=extract_notation(d,channel=0,start_measure=1,end_measure=1,rhythmic=True).staves[0].measures[0]
        self.assertEqual(m.events[-1].duration,F(2))
    def test_inferred_preserves_long_silence(self):
        d=doc([(0,0,240,60)])
        m=extract_notation(d,channel=0,start_measure=1,end_measure=1,rhythmic=True).staves[0].measures[0]
        self.assertEqual(m.events[0].duration,F(1,2))
    def test_inferred_overlap_rejected(self):
        with self.assertRaisesRegex(UnsupportedPassage,'overlapping'):
            extract_notation(doc([(0,0,480,60),(0,240,480,64)]),channel=0,start_measure=1,end_measure=1,rhythmic=True)

if __name__=='__main__': unittest.main()
