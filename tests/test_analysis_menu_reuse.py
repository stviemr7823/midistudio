"""Production review command must never request implicit preparation."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from midi_studio.ui import main_window as main


class AnalysisMenuReuseTests(unittest.TestCase):
    def test_missing_prepared_analysis_does_not_open_worker(self):
        window = SimpleNamespace(
            active_doc=SimpleNamespace(filepath=Path('x.mid'), prepared_analysis=None),
            _load_thread=None,
        )
        with patch.object(main, 'AnalysisContextDialog') as dialog, \
             patch.object(main.QMessageBox, 'information') as notice:
            main.MainWindow.show_analysis_context(window)
            dialog.assert_not_called()
            notice.assert_called_once()

    def test_review_uses_exact_prepared_object(self):
        prepared = object()
        window = SimpleNamespace(
            active_doc=SimpleNamespace(filepath=Path('x.mid'), prepared_analysis=prepared),
            _load_thread=None,
        )
        with patch.object(main, 'AnalysisContextDialog') as dialog:
            main.MainWindow.show_analysis_context(window)
            dialog.assert_called_once_with(Path('x.mid'), parent=window, prepared=prepared)
            dialog.return_value.exec.assert_called_once_with()
            dialog.return_value.deleteLater.assert_called_once_with()

    def test_review_does_not_open_while_loading(self):
        window = SimpleNamespace(active_doc=object(), _load_thread=object())
        with patch.object(main, 'AnalysisContextDialog') as dialog:
            main.MainWindow.show_analysis_context(window)
            dialog.assert_not_called()
