"""Independent playback and rendering SoundFont settings."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from midi_studio.ui.render_tabs import RenderTabsController
from midi_studio.ui.main_window import MainWindow


class SoundFontConfigurationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)

        self.a = str(root / "orchestra.sf2")
        self.b = str(root / "general.sf2")
        self.c = str(root / "additional.sf2")

        for path in (self.a, self.b, self.c):
            Path(path).touch()

        self.settings = QSettings(
            str(root / "settings.ini"),
            QSettings.Format.IniFormat,
        )
        self.settings.setValue("soundfonts", [self.a, self.b])

        self.controller = self.make_controller()

    def make_controller(self):
        controller = RenderTabsController(self.settings)
        controller.load_settings()
        return controller

    def test_legacy_migration(self):
        c = self.controller

        self.assertEqual(
            c.soundfont_library, [self.a, self.b]
        )
        self.assertEqual(c.playback_soundfont, self.b)
        self.assertEqual(
            c.to_synth_config().soundfonts,
            [self.a, self.b],
        )
        self.assertEqual(
            c.to_playback_config().soundfonts,
            [self.b],
        )

    def test_render_reordering_does_not_change_playback(self):
        c = self.controller
        c.sf_list.set_items([self.b, self.a])

        self.assertEqual(
            c.to_synth_config().soundfonts,
            [self.b, self.a],
        )
        self.assertEqual(
            c.to_playback_config().soundfonts,
            [self.b],
        )

    def test_render_removal_does_not_change_playback(self):
        c = self.controller
        c.sf_list.set_items([self.a])

        self.assertEqual(
            c.playback_soundfont_paths(), [self.b]
        )
        self.assertIn(self.b, c.soundfont_library)

    def test_explicit_playback_selection_preserves_render_order(self):
        c = self.controller
        c.set_playback_soundfont(self.a)

        self.assertEqual(
            c.to_playback_config().soundfonts, [self.a]
        )
        self.assertEqual(
            c.to_synth_config().soundfonts,
            [self.a, self.b],
        )

    def test_render_addition_populates_library(self):
        c = self.controller
        c.sf_list.add_paths([self.c])

        self.assertIn(self.c, c.soundfont_library)
        self.assertEqual(c.playback_soundfont, self.b)

    def test_selection_notification(self):
        c = self.controller
        observed = []

        c.playback_soundfont_changed.connect(
            lambda paths: observed.append(paths)
        )

        c.set_playback_soundfont(self.a)
        c.set_playback_soundfont(self.a)
        c.sf_list.add_paths([self.c])

        self.assertEqual(observed, [[self.a]])

    def test_independent_restart_persistence(self):
        c = self.controller
        c.set_playback_soundfont(self.a)
        c.sf_list.set_items([self.b, self.c])
        c.save_settings()
        self.settings.sync()

        restored = self.make_controller()

        self.assertEqual(restored.playback_soundfont, self.a)
        self.assertEqual(
            restored.sf_list.items(), [self.b, self.c]
        )

    def test_empty_render_stack_survives_restart(self):
        c = self.controller
        c.sf_list.set_items([])
        c.save_settings()

        restored = self.make_controller()

        self.assertEqual(restored.sf_list.items(), [])
        self.assertEqual(restored.playback_soundfont, self.b)

    def test_missing_selection_is_rejected(self):
        c = self.controller

        with self.assertRaises(ValueError):
            c.set_playback_soundfont(self.a + ".missing")

        self.assertEqual(c.playback_soundfont, self.b)

    def test_missing_remembered_bank_does_not_select_another(self):
        Path(self.b).unlink()

        restored = self.make_controller()

        self.assertEqual(restored.playback_soundfont, self.b)

    def test_shared_gain_is_preserved(self):
        c = self.controller
        c.gain.setValue(0.42)

        self.assertAlmostEqual(
            c.to_playback_config().gain, 0.42
        )
        self.assertAlmostEqual(
            c.to_synth_config().gain, 0.42
        )

    def test_legacy_setting_remains_unchanged(self):
        c = self.controller
        c.sf_list.set_items([self.c])
        c.save_settings()

        self.assertEqual(
            self.settings.value("soundfonts", [], type=list),
            [self.a, self.b],
        )


if __name__ == "__main__":
    unittest.main()
