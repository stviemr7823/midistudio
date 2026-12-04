"""Shared selector, independent render configuration and legacy layer preservation."""
from pathlib import Path
import tempfile
import unittest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from midi_studio.ui.render_tabs import RenderTabsController
from midi_studio.ui.playback_soundfont import PlaybackSoundFontBar


class RenderSoundFontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a, self.b, self.d = [str(Path(tmp.name) / n) for n in ('a.sf2', 'b.sf2', 'd.sf2')]
        for p in (self.a, self.b, self.d):
            Path(p).touch()
        self.settings = QSettings(str(Path(tmp.name) / 'settings.ini'), QSettings.Format.IniFormat)
        self.settings.setValue('soundfonts', [self.a, self.b])
        self.c = RenderTabsController(self.settings)
        self.c.load_settings()
        self.r = self.c.render_soundfont_bar
        self.p = PlaybackSoundFontBar(self.c)

    def test_existing_stack_is_explicit_and_preserved(self):
        self.assertEqual(self.r.combo.currentText(), 'Layered stack (2 banks)')
        self.assertEqual(self.c.to_synth_config().soundfonts, [self.a, self.b])
        self.assertTrue(self.c.sf_list.isHidden())

    def test_single_render_selection(self):
        observed = []
        self.c.playback_soundfont_changed.connect(observed.append)
        self.r._select(self.r.combo.findData(self.a))
        self.assertEqual(self.c.to_synth_config().soundfonts, [self.a])
        self.assertEqual(self.p.combo.currentData(), self.b)
        self.assertEqual(observed, [])

    def test_playback_selection_leaves_rendering_alone(self):
        self.p._select(self.p.combo.findData(self.a))
        self.assertEqual(self.c.to_synth_config().soundfonts, [self.a, self.b])

    def test_library_refresh_both_selectors(self):
        self.c.soundfont_library.append(self.d)
        self.c.soundfont_library_changed.emit()
        self.assertGreaterEqual(self.r.combo.findData(self.d), 0)
        self.assertGreaterEqual(self.p.combo.findData(self.d), 0)

    def test_missing_render_bank_rejected(self):
        Path(self.a).unlink()
        self.r.refresh()
        self.r._select(self.r.combo.findData(self.a))
        self.assertEqual(self.c.to_synth_config().soundfonts, [self.a, self.b])
        self.assertEqual(self.r.status.text(), 'SoundFont missing')

    def test_render_selection_persists(self):
        self.r._select(self.r.combo.findData(self.a))
        self.c.save_settings()
        self.settings.sync()
        restored = RenderTabsController(self.settings)
        restored.load_settings()
        self.assertEqual(restored.render_soundfont_bar.combo.currentData(), self.a)
        self.assertEqual(restored.playback_soundfont, self.b)
