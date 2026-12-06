"""Playback selector and independent routing witnesses."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QSizePolicy
from midi_studio.ui.render_tabs import RenderTabsController
from midi_studio.ui.playback_soundfont import PlaybackSoundFontBar
from midi_studio.ui.main_window import MainWindow
from midi_studio.ui.analysis_panel import AnalysisPanel


class PlaybackSoundFontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.a, self.b = [str(root / name) for name in ("a.sf2", "b.sf2")]
        for path in (self.a, self.b):
            Path(path).touch()
        s = QSettings(str(root / "settings.ini"), QSettings.Format.IniFormat)
        s.setValue("soundfonts", [self.a, self.b])
        self.settings = s
        self.c = RenderTabsController(s)
        self.c.load_settings()
        self.bar = PlaybackSoundFontBar(self.c)

    def test_initial_selection(self):
        self.assertEqual(self.bar.combo.currentData(), self.b)

    def test_explicit_selection_independent_of_rendering(self):
        self.bar._select(self.bar.combo.findData(self.a))
        self.assertEqual(self.c.playback_soundfont, self.a)
        self.assertEqual(self.c.sf_list.items(), [self.a, self.b])

    def test_render_change_refreshes_without_selection_signal(self):
        observed = []
        self.c.playback_soundfont_changed.connect(observed.append)
        self.c.sf_list.set_items([self.a])
        self.assertEqual(self.bar.combo.currentData(), self.b)
        self.assertEqual(observed, [])

    def test_missing_bank_is_not_substituted(self):
        Path(self.a).unlink()
        self.bar.refresh()
        self.bar._select(self.bar.combo.findData(self.a))
        self.assertEqual(self.bar.combo.currentData(), self.b)
        self.assertEqual(self.c.playback_soundfont, self.b)

    def test_same_selection_can_retry(self):
        observed = []
        self.bar.retry_requested.connect(lambda: observed.append(True))
        self.bar._select(self.bar.combo.findData(self.b))
        self.assertEqual(observed, [True])

    def test_failed_load_disables_playback(self):
        from midi_studio.audio.models import SynthConfig
        from midi_studio.playback.ladspa_config import EffectsConfig

        w = SimpleNamespace(settings=self.settings, _sync_timer=Mock(), transport=Mock(),
            live_player=Mock(), render_tabs=Mock(), play_pause_act=Mock(),
            stop_act=Mock(), playback_soundfont_bar=Mock(), log=Mock())

        config = SynthConfig()
        config.polyphony = 256

        w.render_tabs.to_playback_config.return_value = config
        w.live_player.available = True
        w.live_player.load_midi.return_value = False

        doc = SimpleNamespace(
            duration_seconds=10,
            filepath=Path("test.mid"),
            activity=SimpleNamespace(peak_polyphony=100),
        )

        self.assertFalse(MainWindow._prepare_live_playback(w, doc))

        w.live_player.load_midi.assert_called_once()

        path_arg, effective_config, effects = (
            w.live_player.load_midi.call_args.args
        )

        self.assertEqual(effects, EffectsConfig())
        self.assertEqual(path_arg, doc.filepath)
        self.assertEqual(effective_config.polyphony, 400)
        self.assertEqual(config.polyphony, 256)
        self.assertIsNot(effective_config, config)

        w.log.appendPlainText.assert_called_once_with(
            "Playback voice capacity: 400"
        )
        w.play_pause_act.setEnabled.assert_called_once_with(False)
        w.transport.set_enabled_state.assert_called_once_with(False)
        w.stop_act.setEnabled.assert_called_once_with(False)
        w.playback_soundfont_bar.set_status.assert_called_once_with("Playback load failed — see Log")

    def test_disabled_playback_does_not_start(self):
        w = SimpleNamespace(
            _load_thread=None,
            active_doc=object(),
            live_player=Mock(),
            play_pause_act=Mock(),
        )
        w.live_player.available = True
        w.play_pause_act.isEnabled.return_value = False
        MainWindow._toggle_play_pause(w)
        w.live_player.play.assert_not_called()


    def test_preparing_document_prevents_playback(self):
        w = SimpleNamespace(
            _load_thread=object(),
            active_doc=object(),
            live_player=Mock(),
            play_pause_act=Mock(),
        )

        w.live_player.available = True
        w.play_pause_act.isEnabled.return_value = True

        MainWindow._toggle_play_pause(w)

        w.live_player.play.assert_not_called()
        w.live_player.resume.assert_not_called()
        w.live_player.pause.assert_not_called()


    def test_selector_has_fixed_vertical_policy(self):
        self.assertEqual(
            self.bar.sizePolicy().verticalPolicy(),
            QSizePolicy.Policy.Fixed,
        )

    def test_overview_preserves_space_for_brief(self):
        panel = AnalysisPanel()
        layout = panel.layout()
        layout.insertWidget(0, self.bar, 0)
        layout.setStretch(0, 0)
        layout.setStretch(1, 1)

        panel.resize(1000, 360)
        panel.show()
        self.app.processEvents()

        try:
            initial_height = self.bar.height()
            initial_brief_height = panel.brief_view.height()

            panel.resize(1000, 600)
            self.app.processEvents()

            self.assertLessEqual(
                abs(self.bar.height() - initial_height), 2
            )
            self.assertLessEqual(
                self.bar.height(),
                self.bar.sizeHint().height() + 2,
            )
            self.assertGreaterEqual(
                panel.brief_view.height() - initial_brief_height,
                220,
            )
        finally:
            panel.close()
