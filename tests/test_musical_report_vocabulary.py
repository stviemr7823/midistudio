import unittest
from midi_studio.engine.theory_report import (
    musical_tempo, musical_meter, musical_duration, rhythmic_contrast_description,
)

class MusicalReportVocabularyTests(unittest.TestCase):
    def test_compound_pulse(self):
        self.assertIn('Andante-range (dotted quarter note = 100.0', musical_tempo(150, [(6,8)]))
    def test_alla_breve(self):
        self.assertIn('half note = 80.0', musical_tempo(160, [(2,2)]))
    def test_mixed_pulse_abstention(self):
        self.assertEqual(musical_tempo(120, [(4,4),(6,8)]), '')
    def test_meter(self):
        self.assertEqual(musical_meter(9,8), 'compound triple meter (9/8)')
        self.assertIn('grouping unspecified', musical_meter(7,8))
    def test_durations(self):
        self.assertEqual(musical_duration(.125), 'thirty-second note in length')
        self.assertEqual(musical_duration(.375), 'dotted sixteenth note in length')
        self.assertIn('approximately sixteenth note', musical_duration(.251))
        self.assertIn('no clear conventional value', musical_duration(9.0))
    def test_contrast(self):
        self.assertEqual(rhythmic_contrast_description({'offbeat_share':2,'grid_entropy':1}), 'variety of rhythmic placements, offbeat activity')
