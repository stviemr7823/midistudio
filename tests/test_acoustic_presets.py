import tempfile
import unittest
from pathlib import Path
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from midi_studio.audio.acoustic_presets import ACOUSTIC_PRESETS
from midi_studio.ui.render_tabs import RenderTabsController
from midi_studio.ui.widgets import REVERB_PRESETS

class AcousticPresetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.settings = QSettings(str(Path(tmp.name)/"settings.ini"), QSettings.Format.IniFormat)
        self.c = RenderTabsController(self.settings)

    def test_profiles(self):
        self.assertEqual(len(ACOUSTIC_PRESETS), 4)
        for name, values in ACOUSTIC_PRESETS.items():
            self.assertEqual(REVERB_PRESETS[name], values)
            self.assertTrue(all(0 <= v <= 1 for v in values))

    def test_apply_and_shared_mapping(self):
        name = "Concert hall (recommended width)"
        self.c.rv_preset.combo.setCurrentText(name)
        self.c.rv_preset.apply()
        for cfg in (self.c.to_synth_config(), self.c.to_playback_config()):
            r = cfg.reverb
            self.assertEqual((r.room_size,r.damping,r.width,r.level), ACOUSTIC_PRESETS[name])

    def test_legacy_value_preserved(self):
        self.settings.setValue("rv_width", 50.0)
        self.c.load_settings()
        self.assertEqual(self.c.to_synth_config().reverb.width, 50.0)
        self.assertIn("above 1", self.c.rv_width_warning.text())
        self.c.save_settings()
        self.assertEqual(float(self.settings.value("rv_width")), 50.0)

    def test_custom_profile(self):
        self.settings.setValue("presets_reverb", '{"Old":[0.5,0.3,12,0.4]}')
        self.c.rv_preset.refresh(select="* Old")
        self.c.rv_preset.apply()
        self.assertEqual(self.c.rv_width.value(), 12)

    def test_independent_native_effect_switches(self):
        for reverb, chorus in ((True, True), (True, False),
                               (False, True), (False, False)):
            with self.subTest(reverb=reverb, chorus=chorus):
                self.c.reverb_on.setChecked(reverb)
                self.c.chorus_on.setChecked(chorus)
                for cfg in (self.c.to_synth_config(),
                            self.c.to_playback_config()):
                    self.assertEqual(cfg.reverb.enabled, reverb)
                    self.assertEqual(cfg.chorus.enabled, chorus)
