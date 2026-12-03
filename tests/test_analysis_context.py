import tempfile
import unittest

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from midi_studio.ui.analysis_context import (
    AnalysisContextDialog,
    load_analysis_context,
)


from midi_studio.engine.theory_report import PRESENTATION_VERSION

MODULE = "midi_studio.ui.analysis_context"


class AnalysisContextTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = (
            QApplication.instance()
            or QApplication([])
        )

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()

        self.database = (
            Path(self.temp.name) / "evidence.sqlite3"
        )

    def tearDown(self):
        self.temp.cleanup()

    def wait_for_dialog(self, dialog):

        if not dialog._busy:
            return

        loop = QEventLoop()

        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)

        dialog.worker.finished.connect(loop.quit)

        timer.start(5000)

        if dialog._busy:
            loop.exec()

        timer.stop()

        self.app.processEvents()

        self.assertFalse(
            dialog._busy,
            "Dialog did not receive completion",
        )

    def close_dialog(self, dialog):
        if dialog.worker.isRunning():
            dialog.worker.wait()

        self.app.processEvents()
        dialog.close()
        dialog.deleteLater()
        self.app.processEvents()

    def test_report_retrieval_verbatim(self):

        report = "# Musical Analysis\n\nEvidence.\n"

        with (
            patch(f"{MODULE}.EvidenceStore") as store,
            patch(
                f"{MODULE}.publish_theory",
                return_value=("analysis-id", True),
            ),
        ):
            store.return_value.record.return_value = (
                SimpleNamespace(
                    payload={"text": report, "presentation_version": PRESENTATION_VERSION}
                )
            )

            text, reused = load_analysis_context(
                Path("sample.mid"),
                self.database,
            )

        self.assertEqual(text, report)
        self.assertTrue(reused)

    def test_legacy_report_reuses_structured_evidence(self):
        with (
            patch(f"{MODULE}.EvidenceStore") as store,
            patch(f"{MODULE}.publish_theory", return_value=("analysis-id", True)),
            patch(f"{MODULE}.recover_report_evidence", return_value={"fixture": True}) as recover,
            patch(f"{MODULE}.render_theory_report", return_value="Revised report") as render,
        ):
            store.return_value.record.return_value = SimpleNamespace(payload={"text": "Old report"})
            records = store.return_value.iter_records.return_value
            text, reused = load_analysis_context(Path("sample.mid"), self.database)
            self.assertEqual(text, "Revised report")
            self.assertTrue(reused)
            recover.assert_called_once_with(records)
            render.assert_called_once_with({"fixture": True})
            store.return_value.iter_records.assert_called_once_with("analysis-id")
            store.return_value.publish.assert_not_called()

    def test_missing_report(self):

        with (
            patch(f"{MODULE}.EvidenceStore") as store,
            patch(
                f"{MODULE}.publish_theory",
                return_value=("analysis-id", False),
            ),
        ):
            store.return_value.record.return_value = None

            with self.assertRaises(RuntimeError):

                load_analysis_context(
                    Path("sample.mid"),
                    self.database,
                )

    def test_generated_context_dialog(self):

        report = "# Musical Analysis\n\nEvidence.\n"

        with patch(
            f"{MODULE}.load_analysis_context",
            return_value=(report, False),
        ):
            dialog = AnalysisContextDialog(
                "sample.mid",
                database=self.database,
            )

            try:
                self.wait_for_dialog(dialog)

                self.assertTrue(
                    dialog.text.isReadOnly()
                )

                self.assertEqual(
                    dialog.text.toPlainText(),
                    report,
                )

                self.assertTrue(
                    dialog.copy_btn.isEnabled()
                )

                self.assertTrue(
                    dialog.close_btn.isEnabled()
                )

                self.assertEqual(
                    dialog.status_label.text(),
                    "Analysis complete.",
                )

                dialog.copy_text()

                self.assertEqual(
                    self.app.clipboard().text(),
                    report,
                )

            finally:
                self.close_dialog(dialog)

    def test_cached_context_dialog(self):

        with patch(
            f"{MODULE}.load_analysis_context",
            return_value=("Cached report", True),
        ):
            dialog = AnalysisContextDialog(
                "sample.mid",
                database=self.database,
            )

            try:
                self.wait_for_dialog(dialog)

                self.assertEqual(
                    dialog.status_label.text(),
                    "Retrieved from persistent cache.",
                )

                self.assertEqual(
                    dialog.text.toPlainText(),
                    "Cached report",
                )

            finally:
                self.close_dialog(dialog)

    def test_worker_error(self):

        with patch(
            f"{MODULE}.load_analysis_context",
            side_effect=RuntimeError(
                "Diagnostic failure"
            ),
        ):
            dialog = AnalysisContextDialog(
                "sample.mid",
                database=self.database,
            )

            try:
                self.wait_for_dialog(dialog)

                self.assertEqual(
                    dialog.status_label.text(),
                    "Analysis failed.",
                )

                self.assertIn(
                    "Diagnostic failure",
                    dialog.text.toPlainText(),
                )

                self.assertFalse(
                    dialog.copy_btn.isEnabled()
                )

                self.assertTrue(
                    dialog.close_btn.isEnabled()
                )

            finally:
                self.close_dialog(dialog)


if __name__ == "__main__":
    unittest.main()
