"""Render workspace behavior without launching audio rendering."""

import unittest
from unittest.mock import Mock

from PySide6.QtWidgets import (
    QApplication,
    QPushButton,
    QTabWidget,
    QWidget,
)

from midi_studio.ui.main_window import MainWindow


class RenderWorkspaceTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = Mock()

        self.window.tabs = QTabWidget()
        self.addCleanup(self.window.tabs.close)

        self.queue = QWidget()
        self.log = QWidget()

        self.window.render_tabs.files_tab = self.queue
        self.window.log = self.log

        self.window.tabs.addTab(self.queue, "Render Queue")
        self.window.tabs.addTab(self.log, "Log")

        self.window.render_btn = QPushButton("Render")
        self.window.cancel_btn = QPushButton("Cancel")

        self.validated = (["sample.mid"], object(), object())
        self.window._validate_render_inputs.return_value = (
            self.validated
        )

    def test_start_render_keeps_queue_visible(self):
        self.window.tabs.setCurrentWidget(self.log)

        MainWindow._start_render(self.window)

        self.assertIs(
            self.window.tabs.currentWidget(),
            self.queue,
        )

        self.window.batch_runner.start_batch.assert_called_once_with(
            *self.validated
        )

    def test_command_preview_opens_log(self):
        self.window.tabs.setCurrentWidget(self.queue)

        self.window.batch_runner.preview_command.return_value = [
            "fluidsynth example"
        ]

        # Substitute a log that supports the original logging API.
        from PySide6.QtWidgets import QPlainTextEdit

        log = QPlainTextEdit()
        self.window.log = log
        self.window.tabs.addTab(log, "Command log")

        MainWindow._show_command(self.window)

        self.assertIs(self.window.tabs.currentWidget(), log)
        self.assertEqual(log.toPlainText(), "fluidsynth example")

    def test_running_state_and_tab_title(self):
        MainWindow._set_running(self.window, True)

        self.assertFalse(self.window.render_btn.isEnabled())
        self.assertTrue(self.window.cancel_btn.isEnabled())
        self.assertEqual(
            self.window.tabs.tabText(0),
            "Render Queue (Running)",
        )

        MainWindow._set_running(self.window, False)

        self.assertTrue(self.window.render_btn.isEnabled())
        self.assertFalse(self.window.cancel_btn.isEnabled())
        self.assertEqual(
            self.window.tabs.tabText(0),
            "Render Queue",
        )

    def test_invalid_render_does_not_change_workspace(self):
        self.window._validate_render_inputs.return_value = None
        self.window.tabs.setCurrentWidget(self.log)

        MainWindow._start_render(self.window)

        self.assertIs(
            self.window.tabs.currentWidget(),
            self.log,
        )
        self.window.batch_runner.start_batch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
