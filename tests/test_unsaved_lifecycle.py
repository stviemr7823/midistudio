import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from midi_studio.ui import main_window as main


class UnsavedLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.owner = SimpleNamespace(dirty=True, revision=1,
                                     source_path=Path('specimen.mid'))
        self.window = SimpleNamespace(
            _working_midi=self.owner,
            live_player=SimpleNamespace(is_playing=False, is_paused=False),
            _stop_playback=Mock(),
            _save_midi=Mock(side_effect=self.save),
        )
        self.buttons = main.QMessageBox.StandardButton

    def save(self):
        self.owner.dirty = False
        return True

    def confirm(self, answer):
        with patch.object(main.QMessageBox, 'question', return_value=answer) as prompt:
            result = main.MainWindow._confirm_discard_edits(self.window)
        return result, prompt

    def test_clean_document(self):
        self.owner.dirty = False
        result, prompt = self.confirm(self.buttons.Cancel)
        self.assertTrue(result)
        prompt.assert_not_called()
        self.window._save_midi.assert_not_called()

    def test_cancel_default(self):
        result, prompt = self.confirm(self.buttons.Cancel)
        self.assertFalse(result)
        self.assertEqual(prompt.call_args.args[-1], self.buttons.Cancel)
        self.assertTrue(self.owner.dirty)
        self.window._save_midi.assert_not_called()

    def test_discard(self):
        self.assertTrue(self.confirm(self.buttons.Discard)[0])
        self.assertTrue(self.owner.dirty)
        self.window._save_midi.assert_not_called()

    def test_save(self):
        self.assertTrue(self.confirm(self.buttons.Save)[0])
        self.window._save_midi.assert_called_once_with()
        self.assertFalse(self.owner.dirty)

    def test_failed_or_cancelled_save(self):
        self.window._save_midi.side_effect = None
        self.window._save_midi.return_value = False
        self.assertFalse(self.confirm(self.buttons.Save)[0])
        self.assertTrue(self.owner.dirty)

    def test_save_during_playback(self):
        for playing, paused in ((True, False), (False, True)):
            with self.subTest(playing=playing, paused=paused):
                self.owner.dirty = True
                self.window.live_player.is_playing = playing
                self.window.live_player.is_paused = paused
                self.window._stop_playback.reset_mock()
                self.assertTrue(self.confirm(self.buttons.Save)[0])
                self.window._stop_playback.assert_called_once_with()

    def test_stale_confirmation(self):
        def changed(*args):
            self.owner.revision += 1
            return self.buttons.Discard
        with patch.object(main.QMessageBox, 'question', side_effect=changed):
            self.assertFalse(main.MainWindow._confirm_discard_edits(self.window))
        self.window._save_midi.assert_not_called()
