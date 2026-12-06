import unittest
from midi_studio.engine.theory_report import (expressive_characteristics_lines, accompaniment_lines, articulation_characteristics_lines)

class MusicalExpressionVocabulary(unittest.TestCase):
    def test_dynamic_trends(self):
        row=dict(start=1,end=4,channel=0,initial=60,final=75,density_min=2,density_max=4,direction='rising')
        data=dict(tempo_trends=[],abrupt_passages=[],dynamic_trends=[row,dict(row,direction='falling',initial=75,final=60)],dynamic_contrasts=[])
        text=' '.join(expressive_characteristics_lines(data,{}))
        self.assertIn('Crescendo-like dynamic development',text)
        self.assertIn('Diminuendo-like dynamic development',text)
        self.assertNotIn('attack density',text)
        self.assertIn('not recovered score markings',text)
    def test_accompaniment(self):
        row=dict(kind='broken triad',channel=0,start_measure=1,end_measure=2,view='lowest attack',cycles=3,attacks=9,example_cells=[[[60],[64],[67]]],changed_cycles=1)
        text=' '.join(accompaniment_lines(dict(examples=[row]),{}))
        self.assertIn('Broken-triad figuration',text)
        self.assertIn('lowest notes at each onset',text)
        self.assertIn('C4–E4–G4',text)
        self.assertIn('Musical function remains unverified',text)
    def test_articulation(self):
        row=dict(channel=0,measures=[1,2],kind='detached',interval_count=4,mean_ratio=.5)
        data=dict(coverage=dict(retained_notes=5,source_notes=5),coverage_fraction=1,extended_alternation_count=0,selected=dict(detached=[row]))
        text=' '.join(articulation_characteristics_lines(data,{}))
        self.assertIn('Detached (staccato-like)',text)
        self.assertIn('mean MIDI note length',text)
    def test_ornament_pitch_names(self):
        row=dict(channel=0,measures=[1,1],kind='trill_like',pitches=[60,62,60,62],span_seconds=.2)
        data=dict(coverage=dict(retained_notes=4,source_notes=4),coverage_fraction=1,extended_alternation_count=0,selected=dict(trill_like=[row]))
        text=' '.join(articulation_characteristics_lines(data,{}))
        self.assertIn('Trill-like figure; notes C4–D4–C4–D4',text)
        self.assertNotIn('MIDI pitches',text)
