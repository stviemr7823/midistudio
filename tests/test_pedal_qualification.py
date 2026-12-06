import unittest
from fractions import Fraction
from test_harmonic_figuration import rep
from midi_studio.score.harmonic_figuration import analyze_bass
from midi_studio.score.pedal_qualification import qualify_pedals
from midi_studio.score.tonality import (TonalEvidence,TonalWeighting,TonalStatus,
    TonalCandidate,TonalInterpretation,TonalWindow)


def tonal(pc=1, start=0, end=480, margin=.2):
    return TonalInterpretation(TonalEvidence(Fraction(start),Fraction(end),
        TonalWeighting.VERTICAL_DURATION,(Fraction(1),)*12),TonalStatus.INTERPRETED,
        (TonalCandidate('key',pc,'minor',.9),TonalCandidate('other',(pc+1)%12,'major',.9-margin)))


def fixture(extra=None):
    return rep([(0,44,0,480),(0,64,0,120),(0,65,120,120),(0,66,240,120)] +
               ([(0,56,0,480)] if extra is None else extra))


class PedalTests(unittest.TestCase):
    def run_case(self,r=None,**kw):
        r=fixture() if r is None else r
        return qualify_pedals(r,analyze_bass(r),**kw)
    def test_dominant_octave(self):
        s=self.run_case(overall=tonal())['examples'][0]
        self.assertEqual((s.classification,s.continuous_octave_pitches,s.octave_note_ids),
                         ('dominant_pedal_candidate',(56,),(4,)))
    def test_local_priority(self):
        s=self.run_case(overall=tonal(),windows=[TonalWindow(1,1,tonal(8))])['examples'][0]
        self.assertEqual((s.classification,s.tonal_source),('tonic_pedal_candidate','local'))
    def test_conflicting_local(self):
        s=self.run_case(overall=tonal(),windows=[TonalWindow(1,1,tonal()),TonalWindow(1,1,tonal(8))])['examples'][0]
        self.assertEqual((s.classification,s.tonal_source),('pedal_candidate','conflicting_local'))
    def test_short_local_coverage(self):
        s=self.run_case(overall=tonal(),windows=[TonalWindow(1,1,tonal(end=100))])['examples'][0]
        self.assertEqual(s.tonal_source,'insufficient_local_coverage')
    def test_weak_tonality(self):
        self.assertEqual(self.run_case(overall=tonal(margin=.01))['examples'][0].classification,'pedal_candidate')
    def test_octave_gap(self):
        s=self.run_case(fixture([(0,56,0,200),(0,56,201,279)]))['examples'][0]
        self.assertEqual(s.continuous_octave_pitches,())
    def test_octave_rearticulation(self):
        s=self.run_case(fixture([(0,56,0,200),(0,56,200,280)]))['examples'][0]
        self.assertEqual(s.continuous_octave_pitches,(56,))
    def test_static_upper(self):
        s=self.run_case(rep([(0,44,0,480),(0,64,0,480),(0,67,0,480)]),overall=tonal())['examples'][0]
        self.assertEqual(s.classification,'sustained_bass')
    def test_retention(self):
        x=self.run_case(max_examples=0)
        self.assertEqual((x['examined_retained_spans'],x['counts'],x['examples']),(1,{'pedal_candidate':1},()))
    def test_empty(self):
        self.assertEqual(self.run_case(rep([]))['examined_retained_spans'],0)
