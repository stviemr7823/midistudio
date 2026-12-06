"""Deterministic preparation and reuse witnesses."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from midi_studio.ui import analysis_context as ctx
from midi_studio.ui import main_window as main


class PreparedAnalysisTests(unittest.TestCase):
    def test_preparation_retains_evidence_without_lm(self):
        evidence = {"source": {"name": "Example", "midi_sha256": "a" * 64},
                    "musical_preparation": {
                        "briefing": {"format": "musical-briefing-v2",
                                     "source": {"midi_sha256": "a" * 64}},
                        "evidence": {"motivic": {}, "harmonic": {}, "observations": {}},
                        "summary": "Prepared summary"}}
        with patch.object(ctx, "EvidenceStore") as store, \
             patch.object(ctx, "publish_theory", return_value=("id", True)) as publish, \
             patch.object(ctx, "recover_report_evidence", return_value=evidence) as recover, \
             patch.object(ctx, "render_general_summary", return_value="Summary"), \
             patch.object(ctx, "generate_review") as lm:
            store.return_value.record.return_value = SimpleNamespace(payload={
                "text": "Detail", "presentation_version": ctx.PRESENTATION_VERSION})
            prepared = ctx.prepare_analysis("x.mid", "db")
            self.assertIs(prepared.evidence, evidence)
            self.assertEqual(prepared.products[:3], ("Detail", True, "Prepared summary"))
            recover.assert_called_once()
            publish.assert_called_once_with(store.return_value, Path("x.mid"), include_briefing=True)
            lm.assert_not_called()

    def test_missing_evidence_rejects_preparation(self):
        with patch.object(ctx, "load_analysis_context", return_value=(
            "Detail", True, None, None, "Unavailable")):
            with self.assertRaises(RuntimeError):
                ctx.prepare_analysis("x.mid", "db")

    def test_prepared_review_skips_deterministic_loader(self):
        prepared = ctx.PreparedAnalysis(("Detail", True, "Summary", "{}", ""), {})
        worker = ctx._ContextWorker("x.mid", "db", prepared=prepared)
        with patch.object(ctx, "load_analysis_context") as load, \
             patch.object(ctx, "generate_review", return_value="Review") as lm:
            worker.run()
        load.assert_not_called()
        lm.assert_not_called()
        self.assertEqual(worker.review_error, "Compatible musical briefing unavailable.")
        self.assertEqual(worker.summary_text, "Summary")

    def test_loader_publishes_only_prepared_document(self):
        worker = main._MidiLoadWorker(Path("x.mid"), None)
        doc = SimpleNamespace()
        prepared = object()
        received = []
        worker.finished.connect(lambda d: received.append(d.prepared_analysis))
        with patch.object(main, "analyze_midi", return_value=doc), \
             patch.object(main, "prepare_analysis", return_value=prepared):
            worker.run()
        self.assertEqual(received, [prepared])

    def test_loader_failure_does_not_publish(self):
        worker = main._MidiLoadWorker(Path("x.mid"), None)
        received, errors = [], []
        worker.finished.connect(received.append)
        worker.failed.connect(errors.append)
        with patch.object(main, "analyze_midi", return_value=SimpleNamespace()), \
             patch.object(main, "prepare_analysis", side_effect=ValueError("bad evidence")):
            worker.run()
        self.assertEqual(received, [])
        self.assertEqual(errors, ["bad evidence"])
