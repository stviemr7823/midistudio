import tempfile
import unittest

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from midi_studio.ui.analysis_context import (
    AnalysisContextDialog,
    ReviewError,
    PreparedAnalysis,
    load_analysis_context,
)


from midi_studio.engine.theory_report import PRESENTATION_VERSION

MODULE = "midi_studio.ui.analysis_context"


def prepared_fixture(products):
    source = {"midi_sha256": "a" * 64}
    return PreparedAnalysis(products, {"source": source,
        "musical_preparation": {"briefing": {"format": "musical-briefing-v2", "source": source},
            "summary": "General summary", "evidence": {"motivic": {}, "harmonic": {}, "observations": {}}}})



class AnalysisContextTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = (
            QApplication.instance()
            or QApplication([])
        )

    def setUp(self):
        # Every dialog test must remain offline.
        self.review_patch = patch(
            f"{MODULE}.generate_review",
            side_effect=ReviewError("Offline test."),
        )
        self.review = self.review_patch.start()
        self.addCleanup(self.review_patch.stop)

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
            f"{MODULE}.prepare_analysis",
            return_value=prepared_fixture((report, False, "General summary", "{}", "")),
        ):
            dialog = AnalysisContextDialog(
                "sample.mid",
                database=self.database,
            )

            try:
                self.wait_for_dialog(dialog)
                self.assertEqual(dialog.tabs.currentIndex(), 1)
                self.assertTrue(dialog.export_btn.isEnabled())
                self.assertEqual(dialog.detail_view.toPlainText(), dialog.worker.result[0])

                self.assertTrue(
                    dialog.summary_view.isReadOnly()
                )

                self.assertEqual(
                    dialog.summary_view.toPlainText(),
                    "General summary",
                )

                self.assertTrue(
                    dialog.copy_btn.isEnabled()
                )

                self.assertTrue(
                    dialog.close_btn.isEnabled()
                )

                self.assertEqual(
                    dialog.status_label.text(),
                    "Showing deterministic summary. Offline test.",
                )

                dialog.copy_text()

                self.assertEqual(
                    self.app.clipboard().text(),
                    "General summary",
                )

            finally:
                self.close_dialog(dialog)

    def test_cached_context_dialog(self):

        with patch(
            f"{MODULE}.prepare_analysis",
            return_value=prepared_fixture(("Cached report", True)),
        ):
            dialog = AnalysisContextDialog(
                "sample.mid",
                database=self.database,
            )

            try:
                self.wait_for_dialog(dialog)
                self.assertEqual(dialog.tabs.currentIndex(), 2)
                self.assertFalse(dialog.export_btn.isEnabled())
                self.review.assert_called_once()
                dialog.copy_text()
                self.assertEqual(self.app.clipboard().text(), "Cached report")

                self.assertEqual(
                    dialog.status_label.text(),
                    "Showing detailed analysis. Offline test.",
                )

                self.assertEqual(
                    dialog.detail_view.toPlainText(),
                    "Cached report",
                )

            finally:
                self.close_dialog(dialog)

    def test_worker_error(self):

        with patch(
            f"{MODULE}.prepare_analysis",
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

                self.review.assert_not_called()

                self.assertFalse(
                    dialog.copy_btn.isEnabled()
                )

                self.assertTrue(
                    dialog.close_btn.isEnabled()
                )

            finally:
                self.close_dialog(dialog)


    def test_lm_review_default(self):

        report = "# Musical Analysis\n\nEvidence.\n"
        review = "A concise musical interpretation."

        self.review.side_effect = None
        self.review.return_value = review

        with patch(
            f"{MODULE}.prepare_analysis",
            return_value=prepared_fixture((report, False, "General summary", "{}", "")),
        ):
            dialog = AnalysisContextDialog(
                "sample.mid",
                database=self.database,
            )

            try:
                self.wait_for_dialog(dialog)

                self.review.assert_called_once()

                self.assertEqual(
                    dialog.text.toPlainText(),
                    review,
                )

                self.assertEqual(
                    dialog.status_label.text(),
                    "Musical review complete.",
                )

                self.assertTrue(dialog.copy_btn.isEnabled())
                self.assertTrue(dialog.close_btn.isEnabled())

                dialog.copy_text()

                self.assertEqual(
                    self.app.clipboard().text(),
                    review,
                )

            finally:
                self.close_dialog(dialog)

    def test_cached_evidence_receives_review(self):

        self.review.side_effect = None
        self.review.return_value = "Review of cached evidence."

        with patch(
            f"{MODULE}.prepare_analysis",
            return_value=prepared_fixture(("Cached report", True, "General summary", "{}", "")),
        ):
            dialog = AnalysisContextDialog(
                "sample.mid",
                database=self.database,
            )

            try:
                self.wait_for_dialog(dialog)

                self.review.assert_called_once()

                self.assertEqual(
                    dialog.text.toPlainText(),
                    "Review of cached evidence.",
                )

            finally:
                self.close_dialog(dialog)

    def test_review_failure_preserves_analysis(self):

        report = "Deterministic musical evidence."

        self.review.side_effect = ReviewError(
            "Review request timed out."
        )

        with patch(
            f"{MODULE}.prepare_analysis",
            return_value=prepared_fixture((report, False, "General summary", "{}", "")),
        ):
            dialog = AnalysisContextDialog(
                "sample.mid",
                database=self.database,
            )

            try:
                self.wait_for_dialog(dialog)
                self.assertEqual(dialog.tabs.currentIndex(), 1)
                self.assertTrue(dialog.export_btn.isEnabled())
                self.assertEqual(dialog.detail_view.toPlainText(), dialog.worker.result[0])

                self.review.assert_called_once()

                self.assertEqual(
                    dialog.summary_view.toPlainText(),
                    "General summary",
                )

                self.assertEqual(
                    dialog.status_label.text(),
                    "Showing deterministic summary. "
                    "Review request timed out.",
                )

                self.assertTrue(dialog.copy_btn.isEnabled())
                self.assertTrue(dialog.close_btn.isEnabled())

                dialog.copy_text()

                self.assertEqual(
                    self.app.clipboard().text(),
                    "General summary",
                )

            finally:
                self.close_dialog(dialog)

    def test_unexpected_review_failure_is_safe(self):

        self.review.side_effect = RuntimeError(
            "Private diagnostic detail"
        )

        with patch(
            f"{MODULE}.prepare_analysis",
            return_value=prepared_fixture(("Original report", False, "General summary", "{}", "")),
        ):
            dialog = AnalysisContextDialog(
                "sample.mid",
                database=self.database,
            )

            try:
                self.wait_for_dialog(dialog)
                self.assertEqual(dialog.tabs.currentIndex(), 1)
                self.assertTrue(dialog.export_btn.isEnabled())
                self.assertEqual(dialog.detail_view.toPlainText(), dialog.worker.result[0])

                self.assertEqual(
                    dialog.summary_view.toPlainText(),
                    "General summary",
                )

                self.assertEqual(
                    dialog.status_label.text(),
                    "Showing deterministic summary. "
                    "Unexpected review failure.",
                )

            finally:
                self.close_dialog(dialog)


    def test_markdown_presentation_and_source_copy(self):
        review = "# Harmony\n\n**B♭** and F♯°\n\n| A | B |\n|---|---|\n| I | V |\n"
        self.review.side_effect = None
        self.review.return_value = review
        with patch(f"{MODULE}.prepare_analysis", return_value=prepared_fixture(("Evidence", False, "General summary", "{}", ""))):
            dialog = AnalysisContextDialog("sample.mid", database=self.database)
            try:
                self.wait_for_dialog(dialog)
                self.assertEqual(dialog.text.document().begin().blockFormat().headingLevel(), 1)
                self.assertIn("<table", dialog.text.document().toHtml())
                self.assertIn("B♭ and F♯°", dialog.text.toPlainText())
                dialog.copy_text()
                self.assertEqual(self.app.clipboard().text(), review.strip())
                self.review.assert_called_once()
            finally:
                self.close_dialog(dialog)

    def test_markdown_exception_preserves_source(self):
        review = "# Original\n\n**Evidence**\n"
        self.review.side_effect = None
        self.review.return_value = review
        with (patch(f"{MODULE}.prepare_analysis", return_value=prepared_fixture(("Evidence", False, "General summary", "{}", ""))),
              patch(f"{MODULE}._render_review", side_effect=RuntimeError("Formatting failed"))):
            dialog = AnalysisContextDialog("sample.mid", database=self.database)
            try:
                self.wait_for_dialog(dialog)
                self.assertEqual(dialog.text.toPlainText(), review.strip())
                dialog.copy_text()
                self.assertEqual(self.app.clipboard().text(), review.strip())
                self.review.assert_called_once()
            finally:
                self.close_dialog(dialog)

    def test_untrusted_markdown_is_inert(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QTextDocument
        review = "# Review\n\n![remote](https://example.invalid/x.png)\n\n![local](file:///etc/passwd)\n\n[Link](https://example.invalid/)\n\n<script>sentinel</script>"
        self.review.side_effect = None
        self.review.return_value = review
        with patch(f"{MODULE}.prepare_analysis", return_value=prepared_fixture(("Evidence", False, "General summary", "{}", ""))):
            dialog = AnalysisContextDialog("sample.mid", database=self.database)
            try:
                self.wait_for_dialog(dialog)
                doc = dialog.text.document()
                html = doc.toHtml().lower()
                self.assertNotIn("<img", html)
                self.assertNotIn("href=", html)
                self.assertNotIn("<script", html)
                self.assertIn("[Image omitted]", dialog.text.toPlainText())
                self.assertIsNone(doc.loadResource(QTextDocument.ResourceType.ImageResource, QUrl("file:///etc/passwd")))
                dialog.copy_text()
                self.assertEqual(self.app.clipboard().text(), review.strip())
            finally:
                self.close_dialog(dialog)


if __name__ == "__main__":
    unittest.main()
