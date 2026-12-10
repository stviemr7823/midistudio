import unittest
from PySide6.QtWidgets import QApplication
from midi_studio.ui.viewport_pitch import PitchViewport
from midi_studio.ui.viewport_melodic_analysis import MelodicAnalysisViewport

class VisualEmphasisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_emphasis_and_legacy_geometry(self):
        view = MelodicAnalysisViewport()
        legacy = PitchViewport()
        notes = [{'classification': i} for i in range(3)]
        heights = [view._note_height_for(n, 8) for n in notes]
        alphas = [view._note_opacity_for(n, False) for n in notes]
        self.assertTrue(heights[0] < heights[1] < heights[2] <= 8)
        self.assertEqual(alphas, [88, 170, 255])
        for n in notes:
            self.assertLess(view._note_opacity_for(n, True), view._note_opacity_for(n, False))
        self.assertEqual(legacy._footer_height(), 28)
        self.assertAlmostEqual(legacy._note_height_for(None, 8), 6.4)
        self.assertEqual(view._footer_height(), 48)
        view.close()
        legacy.close()
