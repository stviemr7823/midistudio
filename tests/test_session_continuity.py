"""Persistent MIDI session preferences."""

import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QSettings

from midi_studio.ui.main_window import MainWindow


class SessionContinuityTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)
        self.settings_path = self.root / "settings.ini"
        self.midi = self.root / "composition.mid"
        self.midi.touch()

        self.window = Mock()
        self.window.settings = QSettings(
            str(self.settings_path),
            QSettings.Format.IniFormat,
        )
        self.window.active_doc = None
        self.window._load_thread = None

        # Isolate the sample path from the actual project.
        module_path = self.root / "midi_studio/ui/main_window.py"
        self.sample = self.root / "sample.mid"

        module_patch = patch(
            "midi_studio.ui.main_window.__file__",
            str(module_path),
        )
        module_patch.start()
        self.addCleanup(module_patch.stop)

    def test_remember_and_recover_settings(self):
        MainWindow._remember_midi(self.window, self.midi)

        recovered = QSettings(
            str(self.settings_path),
            QSettings.Format.IniFormat,
        )

        self.assertEqual(
            recovered.value("session/last_midi_file"),
            str(self.midi),
        )
        self.assertEqual(
            recovered.value("session/last_midi_directory"),
            str(self.root),
        )

    def test_dialog_uses_remembered_directory(self):
        MainWindow._remember_midi(self.window, self.midi)
        self.assertEqual(
            MainWindow._midi_dialog_directory(self.window),
            str(self.root),
        )

    def test_dialog_falls_back_to_home(self):
        self.assertEqual(
            MainWindow._midi_dialog_directory(self.window),
            str(Path.home()),
        )

        self.window.settings.setValue(
            "session/last_midi_directory",
            str(self.root / "missing"),
        )

        self.assertEqual(
            MainWindow._midi_dialog_directory(self.window),
            str(Path.home()),
        )

    def test_restore_existing_midi(self):
        MainWindow._remember_midi(self.window, self.midi)
        MainWindow._restore_last_midi(self.window)

        self.window.load_midi_file.assert_called_once_with(
            self.midi
        )

    def test_restore_missing_or_busy(self):
        MainWindow._restore_last_midi(self.window)
        self.window.load_midi_file.assert_not_called()

        MainWindow._remember_midi(self.window, self.midi)

        self.window._load_thread = Mock()
        MainWindow._restore_last_midi(self.window)
        self.window.load_midi_file.assert_not_called()

        self.window._load_thread = None
        self.window.active_doc = Mock()
        MainWindow._restore_last_midi(self.window)
        self.window.load_midi_file.assert_not_called()

        self.window.active_doc = None
        self.midi.unlink()
        MainWindow._restore_last_midi(self.window)
        self.window.load_midi_file.assert_not_called()


    def test_first_run_loads_sample(self):
        self.sample.touch()

        MainWindow._restore_last_midi(self.window)

        self.window.load_midi_file.assert_called_once_with(
            self.sample
        )

    def test_remembered_file_takes_priority(self):
        self.sample.touch()
        MainWindow._remember_midi(self.window, self.midi)

        MainWindow._restore_last_midi(self.window)

        self.window.load_midi_file.assert_called_once_with(
            self.midi
        )

    def test_missing_history_falls_back_to_sample(self):
        self.sample.touch()
        MainWindow._remember_midi(self.window, self.midi)
        self.midi.unlink()

        MainWindow._restore_last_midi(self.window)

        self.window.load_midi_file.assert_called_once_with(
            self.sample
        )

    def test_no_history_or_sample_starts_empty(self):
        MainWindow._restore_last_midi(self.window)
        self.window.load_midi_file.assert_not_called()


if __name__ == "__main__":
    unittest.main()
