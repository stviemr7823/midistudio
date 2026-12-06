import unittest
from fractions import Fraction as F
from midi_studio.score.musical_terminology import (
    meter_description, conventional_beat, note_value, tempo_description, melodic_interval)

class MusicalTerminologyTests(unittest.TestCase):
    def test_simple_meter(self):
        for n, name in [(2,'duple'),(3,'triple'),(4,'quadruple')]:
            self.assertEqual(meter_description(n,4), 'simple '+name)
            self.assertEqual(conventional_beat(n,4),1)
    def test_compound_meter(self):
        for n,name in [(6,'duple'),(9,'triple'),(12,'quadruple')]:
            self.assertEqual(meter_description(n,8),'compound '+name)
            self.assertEqual(conventional_beat(n,8),F(3,2))
    def test_alla_breve(self):
        self.assertEqual(conventional_beat(2,2),2)
        self.assertEqual(tempo_description(160,[(2,2)])['beat_bpm'],80)
    def test_ambiguous_meter(self):
        self.assertIsNone(conventional_beat(7,8))
        self.assertIsNone(tempo_description(100,[(7,8)]))
    def test_mixed_meter(self):
        self.assertEqual(tempo_description(100,[(3,4),(4,4)])['designation'],'Andante')
        self.assertIsNone(tempo_description(100,[(3,4),(6,8)]))
        self.assertIsNone(tempo_description(100,[]))
    def test_tempo_bounds(self):
        for rate,label in [(39,'Grave'),(40,'Largo'),(60,'Larghetto'),(66,'Adagio'),(76,'Andante'),(108,'Moderato'),(120,'Allegretto'),(132,'Allegro'),(168,'Vivace'),(176,'Presto'),(200,'Presto'),(200.1,'Prestissimo')]:
            self.assertEqual(tempo_description(rate,[(4,4)])['designation'],label)
    def test_compound_tempo(self):
        r=tempo_description(150,[(6,8)])
        self.assertEqual(r['beat_bpm'],100)
        self.assertEqual(r['designation'],'Andante')
    def test_note_values(self):
        for ticks,name in [(1920,'whole'),(960,'half'),(480,'quarter'),(240,'eighth'),(120,'sixteenth'),(60,'thirty-second'),(30,'sixty-fourth')]:
            self.assertEqual(note_value(ticks,480),name+' note')
    def test_dotted_and_triplet(self):
        self.assertEqual(note_value(180,480),'dotted sixteenth note')
        self.assertEqual(note_value(210,480),'double-dotted sixteenth note')
        self.assertEqual(note_value(80,480),'sixteenth note triplet')
    def test_fractional_ticks(self):
        self.assertEqual(note_value(F(5,2),30),'thirty-second note triplet')
    def test_tolerance(self):
        self.assertIsNone(note_value(119,480))
        self.assertEqual(note_value(119,480,relative_tolerance=.02),'approximately sixteenth note')
        self.assertIsNone(note_value(111,480,relative_tolerance=.02))
    def test_interval(self):
        self.assertEqual(melodic_interval(0),'repeated pitch')
        self.assertEqual(melodic_interval(-6),'descending tritone')
        self.assertIn('augmented second',melodic_interval(3))
        self.assertEqual(melodic_interval(12),'ascending octave')
        self.assertEqual(melodic_interval(14),'ascending 1 octave plus 2 semitones')
    def test_invalid(self):
        for args in [(0,480),(1,0),(-1,480)]:
            with self.assertRaises(ValueError): note_value(*args)
        with self.assertRaises(ValueError): tempo_description(float('nan'),[(4,4)])
        with self.assertRaises(ValueError): meter_description(3,5)
        with self.assertRaises(ValueError): melodic_interval(1.5)
