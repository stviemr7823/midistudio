import tempfile
import unittest
from pathlib import Path
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from midi_studio.ui.render_tabs import RenderTabsController
from midi_studio.ui.audio_effects import FACTORY_PRESETS, save_config
from midi_studio.playback.ladspa_config import EffectsConfig

class EffectsPresetUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_factory_profiles(self):
        for name, c in FACTORY_PRESETS.items():
            with self.subTest(name=name):
                self.assertEqual(EffectsConfig.from_dict(c.to_dict()), c)
                c.resolved(44100)
        self.assertEqual(FACTORY_PRESETS['Standard synthesis'], EffectsConfig())

    def test_inline_native_controls(self):
        with tempfile.TemporaryDirectory() as d:
            c = RenderTabsController(QSettings(str(Path(d)/'test.ini'), QSettings.Format.IniFormat))
            self.assertIs(c.rv_room.parentWidget(), c.reverb_on)
            self.assertIs(c.ch_depth.parentWidget(), c.chorus_on)
            c.rv_room.setValue(.6)
            self.assertAlmostEqual(c.to_playback_config().reverb.room_size, .6)
            self.assertAlmostEqual(c.to_synth_config().reverb.room_size, .6)
            c.ch_depth.setValue(12)
            self.assertAlmostEqual(c.to_playback_config().chorus.depth_ms, 12)

    def test_preset_summary(self):
        with tempfile.TemporaryDirectory() as d:
            settings = QSettings(str(Path(d)/'test.ini'), QSettings.Format.IniFormat)
            c = RenderTabsController(settings)
            name = 'Concert hall (GVerb)'
            save_config(settings, FACTORY_PRESETS[name])
            c.refresh_acoustic_summary()
            self.assertEqual(c.acoustic_preset.currentData(), name)
            self.assertIn('GVerb', c.acoustic_summary.text())
            save_config(settings, EffectsConfig((), 'gverb', (), .42))
            c.refresh_acoustic_summary()
            self.assertIsNone(c.acoustic_preset.currentData())

    def test_independent_presets(self):
        from midi_studio.ui.audio_effects import merge_parts, reverb_part, insert_part, REVERB_PROFILES, INSERT_PROFILES
        current = EffectsConfig(("fast",), "gverb", (("fast", "Limit (dB)", -3), ("gverb", "Reverb time (s)", 3.2)), .42)
        changed = merge_parts(REVERB_PROFILES["Intimate recital (Plate)"], current)
        self.assertEqual(insert_part(changed), insert_part(current))
        self.assertEqual(changed.reverb, "plate")
        changed = merge_parts(current, INSERT_PROFILES["No processing"])
        self.assertEqual(reverb_part(changed), reverb_part(current))
        self.assertEqual(changed.chain, ())
        changed = merge_parts(REVERB_PROFILES["Native settings"], current)
        self.assertIsNone(changed.reverb)
        self.assertEqual(insert_part(changed), insert_part(current))

    def test_independent_selector_summary(self):
        from midi_studio.ui.audio_effects import merge_parts, REVERB_PROFILES, INSERT_PROFILES
        with tempfile.TemporaryDirectory() as d:
            settings = QSettings(str(Path(d)/'test.ini'), QSettings.Format.IniFormat)
            c = RenderTabsController(settings)
            combined = merge_parts(REVERB_PROFILES['Concert hall (GVerb)'], INSERT_PROFILES['Peak protection only'])
            save_config(settings, combined)
            c.refresh_acoustic_summary()
            self.assertEqual(c.acoustic_preset.currentData(), 'Concert hall (GVerb)')
            from midi_studio.ui.audio_effects import AudioEffectsDialog
            dialog = AudioEffectsDialog(settings=settings, domain='insert')
            self.assertEqual(dialog.processing_preset.currentData(), 'Peak protection only')
            self.assertEqual(c.reverb_engine.currentData(), 'gverb')

    def test_reverb_dialog_preserves_inserts(self):
        from midi_studio.ui.audio_effects import AudioEffectsDialog, insert_part, load_config
        with tempfile.TemporaryDirectory() as d:
            settings = QSettings(str(Path(d)/'test.ini'), QSettings.Format.IniFormat)
            original = EffectsConfig(("fast",), "gverb", (("fast", "Limit (dB)", -3.12345),), .42)
            save_config(settings, original)
            dialog = AudioEffectsDialog(settings=settings, domain="reverb")
            self.assertTrue(dialog.limiter.isHidden())
            self.assertFalse(dialog.reverb.isHidden())
            dialog.populate(EffectsConfig())
            self.assertEqual(insert_part(dialog.configuration()), insert_part(original))
            self.assertIsNone(dialog.configuration().reverb)
            dialog.reject()
            self.assertEqual(load_config(settings), original)

    def test_insert_dialog_preserves_reverb(self):
        from midi_studio.ui.audio_effects import AudioEffectsDialog, reverb_part, load_config
        with tempfile.TemporaryDirectory() as d:
            settings = QSettings(str(Path(d)/'test.ini'), QSettings.Format.IniFormat)
            original = EffectsConfig(("fast",), "gverb", (("gverb", "Reverb time (s)", 3.12345),), .43219)
            save_config(settings, original)
            dialog = AudioEffectsDialog(settings=settings, domain="insert")
            self.assertTrue(dialog.reverb.isHidden())
            self.assertFalse(dialog.limiter.isHidden())
            dialog.populate(EffectsConfig())
            self.assertEqual(reverb_part(dialog.configuration()), reverb_part(original))
            self.assertEqual(dialog.configuration().chain, ())
            dialog.reject()
            self.assertEqual(load_config(settings), original)

    def test_processing_preset_selection_preserves_reverb(self):
        from midi_studio.ui.audio_effects import AudioEffectsDialog, reverb_part, load_config
        with tempfile.TemporaryDirectory() as d:
            settings = QSettings(str(Path(d)/'test.ini'), QSettings.Format.IniFormat)
            original = EffectsConfig((), 'gverb', (), .42)
            save_config(settings, original)
            dialog = AudioEffectsDialog(settings=settings, domain='insert')
            dialog.processing_preset.setCurrentIndex(dialog.processing_preset.findData('Peak protection only'))
            dialog.apply_processing_preset()
            self.assertEqual(dialog.configuration().chain, ('fast',))
            self.assertEqual(reverb_part(dialog.configuration()), reverb_part(original))
            dialog.reject()
            self.assertEqual(load_config(settings), original)
