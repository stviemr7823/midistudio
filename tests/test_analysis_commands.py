import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
from midi_studio.ui import analysis_context as ctx
from midi_studio.ui import main_window as main


class AnalysisCommandsTests(unittest.TestCase):
    def setUp(self):
        self.prepared = ctx.PreparedAnalysis(('Detail', True, 'Summary', '{}', ''), {})

    def test_summary_and_detail_never_invoke_analysis_or_lm(self):
        for mode in ('summary', 'detail'):
            with self.subTest(mode=mode), \
                    patch.object(ctx, 'load_analysis_context') as load, \
                    patch.object(ctx, 'generate_review') as lm:
                worker = ctx._ContextWorker('x.mid', 'db', prepared=self.prepared, mode=mode)
                worker.run()
                self.assertEqual(worker.result, ('Detail', True))
                self.assertEqual(worker.summary_text, 'Summary')
                load.assert_not_called()
                lm.assert_not_called()

    def test_rerun_forces_preparation_without_lm(self):
        with patch.object(ctx, 'prepare_analysis', return_value=self.prepared) as prep, \
                patch.object(ctx, 'generate_review') as lm:
            worker = ctx._ContextWorker('x.mid', 'db', mode='rerun')
            worker.run()
            prep.assert_called_once_with(Path('x.mid'), Path('db'), force=True)
            self.assertIs(worker.refreshed, self.prepared)
            lm.assert_not_called()

    def test_failed_rerun_has_no_refreshed_evidence(self):
        with patch.object(ctx, 'prepare_analysis', side_effect=ValueError('failed')):
            worker = ctx._ContextWorker('x.mid', 'db', mode='rerun')
            worker.run()
            self.assertIsNone(worker.refreshed)
            self.assertIn('failed', worker.error)

    def test_rerun_blocked_when_editing_prohibited(self):
        window = SimpleNamespace(_patch_allowed=lambda: False)
        with patch.object(main, 'AnalysisContextDialog') as dialog:
            main.MainWindow._rerun_analysis(window)
            dialog.assert_not_called()

    def test_report_command_passes_prepared_evidence_and_mode(self):
        window = SimpleNamespace(active_doc=SimpleNamespace(filepath=Path('x.mid'),
                                 prepared_analysis=self.prepared), _load_thread=None)
        with patch.object(main, 'AnalysisContextDialog') as dialog:
            main.MainWindow.show_analysis_context(window, 'summary')
            dialog.assert_called_once_with(Path('x.mid'), parent=window,
                                           prepared=self.prepared, mode='summary')

    def test_successful_rerun_refreshes_harmony(self):
        doc = SimpleNamespace(prepared_analysis=None)
        owner = SimpleNamespace(revision=1, working_path=Path('x.mid'))
        window = SimpleNamespace(_patch_allowed=lambda: True,
                                 active_doc=doc, _working_midi=owner,
                                 analysis_panel=Mock(), viewport_tabs=Mock(), log=Mock())
        with patch.object(main.QMessageBox, 'question', return_value=main.QMessageBox.StandardButton.Yes), \
                patch.object(main, 'AnalysisContextDialog') as dialog:
            dialog.return_value.worker.error = None
            dialog.return_value.worker.refreshed = self.prepared
            main.MainWindow._rerun_analysis(window)
        self.assertIs(doc.prepared_analysis, self.prepared)
        window.analysis_panel.set_document.assert_called_once_with(doc)
        window.viewport_tabs.refresh_harmony_annotations.assert_called_once_with()
