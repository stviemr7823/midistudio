import unittest
from midi_studio.engine.theory_report import melodic_motion, melodic_direction, melodic_term

class MelodicReportVocabularyTests(unittest.TestCase):
    def test_conjunct(self):
        self.assertEqual(melodic_motion(.8,.1,.1), "predominantly conjunct motion")
    def test_disjunct(self):
        self.assertEqual(melodic_motion(.2,.1,.7), "predominantly disjunct motion")
    def test_repeated(self):
        self.assertEqual(melodic_motion(.2,.7,.1), "predominantly repeated-note motion")
    def test_mixed(self):
        self.assertIn("mixed", melodic_motion(.4,.3,.3))
    def test_direction(self):
        self.assertIn("ascending", melodic_direction(7,2,1))
        self.assertIn("descending", melodic_direction(2,7,1))
        self.assertIn("repeated-note", melodic_direction(1,1,8))
        self.assertIn("mixed", melodic_direction(4,4,0))
    def test_sparse(self):
        self.assertIn("too few", melodic_direction(3,0,0))
        self.assertIn("insufficient", melodic_term({"interval_count": 100, "participating_note_count": 10},100))
