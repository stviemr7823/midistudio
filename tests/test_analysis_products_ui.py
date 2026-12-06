"""Reporting products share one snapshot and retain the established LM input."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from midi_studio.ui import analysis_context as ctx


class AnalysisProductsUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_loader_preserves_legacy_and_new_contract(self):
        evidence = {"source": {"name": "Example"}}
        with patch.object(ctx, "EvidenceStore") as store, \
             patch.object(ctx, "publish_theory", return_value=("id", True)) as publish, \
             patch.object(ctx, "recover_report_evidence", return_value=evidence), \
             patch.object(ctx, "render_general_summary", return_value="Summary\n"):
            store.return_value.record.return_value = SimpleNamespace(payload={
                "text": "Detail\n", "presentation_version": ctx.PRESENTATION_VERSION})
            self.assertEqual(ctx.load_analysis_context("x.mid", "db"), ("Detail\n", True))
            store.return_value.iter_records.assert_not_called()
            result = ctx.load_analysis_context("x.mid", "db", include_products=True)
            self.assertEqual(result[:3], ("Detail\n", True, "Summary\n"))
            self.assertEqual(json.loads(result[3])["evidence"], evidence)
            self.assertEqual(result[4], "")
            store.return_value.iter_records.assert_called_once_with("id")
            self.assertEqual(publish.call_count, 2)

    def test_product_failure_preserves_detail(self):
        with patch.object(ctx, "EvidenceStore") as store, \
             patch.object(ctx, "publish_theory", return_value=("id", True)), \
             patch.object(ctx, "recover_report_evidence", side_effect=ValueError("bad")):
            store.return_value.record.return_value = SimpleNamespace(payload={
                "text": "Detail\n", "presentation_version": ctx.PRESENTATION_VERSION})
            self.assertEqual(ctx.load_analysis_context("x.mid", "db", include_products=True),
                             ("Detail\n", True, None, None, "Structured evidence unavailable."))

    def test_worker_uses_only_compact_briefing(self):
        from test_analysis_context import prepared_fixture
        from midi_studio.engine.briefing_review import INSTRUCTIONS
        worker = ctx._ContextWorker("x.mid", "db", prepared=prepared_fixture(
            ("Detail sentinel", True, "General summary", "{}", "")))
        seen = []
        worker.products_ready.connect(lambda: seen.append(worker.summary_text))
        with patch.object(ctx, "prepare_analysis") as prepare, \
             patch.object(ctx, "generate_review", return_value="**Review**\n") as generate:
            worker.run()
        prepare.assert_not_called()
        generate.assert_called_once()
        payload = generate.call_args.args[0]
        self.assertNotIn("Detail sentinel", payload)
        self.assertEqual(json.loads(payload.split("\n\n", 1)[1]),
                         worker.prepared.evidence["musical_preparation"]["briefing"])
        self.assertEqual(generate.call_args.kwargs, {"instructions": INSTRUCTIONS})
        self.assertEqual(seen, ["General summary"])
        self.assertEqual(worker.review_text, "**Review**")

    def make_dialog(self):
        with patch.object(ctx._ContextWorker, "start"):
            dialog = ctx.AnalysisContextDialog("x.mid", database="db")
        self.addCleanup(dialog.deleteLater)
        dialog.worker.result = ("Detail\n", True)
        dialog.worker.summary_text = "Summary\n"
        dialog.worker.json_text = '{"name":"é"}'
        dialog._analysis_ready()
        return dialog

    def test_tabs_copy_and_json_export(self):
        dialog = self.make_dialog()
        self.assertEqual(dialog.tabs.currentIndex(), 0)
        self.assertTrue(dialog.export_btn.isEnabled())
        self.assertFalse(dialog.copy_btn.isEnabled())
        dialog.worker.review_text = "**Review**\n"
        dialog._analysis_finished()
        self.assertEqual(dialog.tabs.currentIndex(), 0)
        for index, expected in enumerate(("**Review**\n", "Summary\n", "Detail\n")):
            dialog.tabs.setCurrentIndex(index)
            self.assertTrue(dialog.copy_btn.isEnabled())
            dialog.copy_text()
            self.assertEqual(self.app.clipboard().text(), expected)
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "evidence.json"
            self.assertTrue(dialog._write_json(dest))
            self.assertEqual(dest.read_bytes(), dialog.worker.json_text.encode("utf-8"))

    def test_summary_fallback_and_detailed_fallback(self):
        dialog = self.make_dialog()
        dialog.worker.review_error = "Offline."
        dialog._analysis_finished()
        self.assertEqual(dialog.tabs.currentIndex(), 1)
        self.assertEqual(dialog._active_text(), "Summary\n")
        with patch.object(ctx._ContextWorker, "start"):
            second = ctx.AnalysisContextDialog("x.mid", database="db")
        self.addCleanup(second.deleteLater)
        second.worker.result = ("Detail\n", True)
        second.worker.products_warning = "Structured evidence unavailable."
        second.worker.review_error = "Offline."
        second._analysis_finished()
        self.assertEqual(second.tabs.currentIndex(), 2)
        self.assertEqual(second._active_text(), "Detail\n")
        self.assertFalse(second.export_btn.isEnabled())
