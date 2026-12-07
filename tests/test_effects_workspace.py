import tempfile
import unittest
from pathlib import Path
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QPushButton
from midi_studio.ui.render_tabs import RenderTabsController
from midi_studio.ui.audio_effects import save_config
from midi_studio.playback.ladspa_config import EffectsConfig

class EffectsWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_layout_and_summary(self):
        with tempfile.TemporaryDirectory() as d:
            settings = QSettings(str(Path(d)/"test.ini"), QSettings.Format.IniFormat)
            controller = RenderTabsController(settings)
            tab = controller.effects_tab
            self.assertEqual(tab.layout().count(), 1)
            native = tab.layout().itemAt(0).layout()
            self.assertIsNotNone(native)
            self.assertEqual(native.count(), 2)
            self.assertIs(native.itemAt(0).widget(), controller.reverb_on)
            self.assertIs(native.itemAt(1).widget(), controller.chorus_on)
            self.assertTrue(controller.advanced_effects_panel.isHidden())
            self.assertFalse(any("Dry studio" in w.text() for w in tab.findChildren(QPushButton)))
            self.assertIn("Native settings", controller.acoustic_summary.text())
            save_config(settings, EffectsConfig(("fast",), "gverb"))
            controller.refresh_acoustic_summary()
            self.assertIn("GVerb", controller.acoustic_summary.text())
            self.assertIn("Fast Lookahead Limiter", controller.acoustic_summary.text())
