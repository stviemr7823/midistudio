"""Render dialog behavior without launching audio rendering."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QTabWidget, QWidget, QPlainTextEdit
from midi_studio.ui.main_window import MainWindow
from midi_studio.ui.render_tabs import RenderTabsController


class RenderWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = Mock()
        self.window._load_thread = None
        self.window.tabs = QTabWidget()
        self.addCleanup(self.window.tabs.close)
        self.window.render_dialog = QDialog()
        self.addCleanup(self.window.render_dialog.close)
        self.window.log = QPlainTextEdit()
        self.overview = QWidget()
        self.window.tabs.addTab(self.overview, "Overview")
        self.window.tabs.addTab(self.window.log, "Log")
        self.window.render_btn = QPushButton("Render")
        self.window.cancel_btn = QPushButton("Cancel")
        self.window.open_render_btn = QPushButton("Render...")
        self.validated = (["sample.mid"], object(), object())
        self.window._validate_render_inputs.return_value = self.validated
        self.window.show_render_dialog.side_effect = lambda: MainWindow.show_render_dialog(self.window)

    def test_start_render_keeps_dialog_visible(self):
        MainWindow._start_render(self.window)
        self.assertTrue(self.window.render_dialog.isVisible())
        self.assertIs(self.window.tabs.currentWidget(), self.overview)
        self.window.batch_runner.start_batch.assert_called_once_with(*self.validated)

    def test_preparing_document_prevents_rendering(self):
        self.window._load_thread = object()

        MainWindow._start_render(self.window)

        self.window._validate_render_inputs.assert_not_called()
        self.window.show_render_dialog.assert_not_called()
        self.window.batch_runner.start_batch.assert_not_called()

    def test_command_preview_opens_log(self):
        self.window.render_dialog.show()
        self.window.batch_runner.preview_command.return_value = ["fluidsynth example"]
        MainWindow._show_command(self.window)
        self.assertIs(self.window.tabs.currentWidget(), self.window.log)
        self.assertEqual(self.window.log.toPlainText(), "fluidsynth example")
        self.assertFalse(self.window.render_dialog.isVisible())

    def test_running_state_and_dialog_title(self):
        MainWindow._set_running(self.window, True)
        self.assertFalse(self.window.render_btn.isEnabled())
        self.assertTrue(self.window.cancel_btn.isEnabled())
        self.assertIn("Running", self.window.render_dialog.windowTitle())
        self.assertIn("Running", self.window.open_render_btn.text())
        MainWindow._set_running(self.window, False)
        self.assertTrue(self.window.render_btn.isEnabled())
        self.assertFalse(self.window.cancel_btn.isEnabled())
        self.assertEqual(self.window.render_dialog.windowTitle(), "Render MIDI to Audio")
        self.assertEqual(self.window.open_render_btn.text(), "Render...")

    def test_invalid_render_does_not_change_workspace(self):
        self.window._validate_render_inputs.return_value = None
        MainWindow._start_render(self.window)
        self.window.show_render_dialog.assert_not_called()
        self.window.batch_runner.start_batch.assert_not_called()

    def test_dialog_close_and_reopen_preserves_running_state(self):
        MainWindow.show_render_dialog(self.window)
        MainWindow._set_running(self.window, True)
        self.window.render_dialog.close()
        self.assertFalse(self.window.render_dialog.isVisible())
        MainWindow.show_render_dialog(self.window)
        self.assertTrue(self.window.render_dialog.isVisible())
        self.assertTrue(self.window.cancel_btn.isEnabled())
        self.window.batch_runner.cancel.assert_not_called()

    def test_output_controls_moved_and_settings_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.Format.IniFormat)
            c = RenderTabsController(settings)
            for widget in (c.ftype, c.sfmt, c.endian, c.mp3q, c.out_dir, c.suffix):
                self.assertTrue(c.files_tab.isAncestorOf(widget))
                self.assertFalse(c.audio_tab.isAncestorOf(widget))
            for widget in (c.gain, c.rate):
                self.assertTrue(c.audio_tab.isAncestorOf(widget))
            c.ftype.setCurrentText("mp3")
            c.suffix.setText("_render")
            self.assertTrue(c.mp3q.isEnabled())
            self.assertFalse(c.sfmt.isEnabled())
            c.save_settings()
            restored = RenderTabsController(settings)
            restored.load_settings()
            self.assertEqual(restored.to_render_options().file_type, "mp3")
            self.assertEqual(restored.to_render_options().suffix, "_render")
