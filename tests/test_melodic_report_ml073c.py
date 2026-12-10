import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from midi_studio.engine import melodic_report as r

class MelodicReportTests(unittest.TestCase):
    def test_unavailable_and_mismatch(self):
        for snap in (None, SimpleNamespace(source_id="wrong")):
            with patch.object(r, "summarize_melodic") as summarize:
                detail, summary, warning = r.compose_melodic_report("Original", "Summary", {"source":{"midi_sha256":"right"}}, snap)
                self.assertTrue(detail.startswith("Original"))
                self.assertEqual(summary,"Summary")
                self.assertTrue(warning)
                summarize.assert_not_called()

    def test_query_failure_preserves_report(self):
        with patch.object(r, "summarize_melodic", side_effect=ValueError("broken")):
            detail, summary, warning = r.compose_melodic_report("Original", "Summary", {"source":{"midi_sha256":"right"}}, SimpleNamespace(source_id="right"))
        self.assertTrue(detail.startswith("Original"))
        self.assertTrue(warning)

    def test_reference_rendering(self):
        root=Path(os.environ["ML073_REPORT_SUMMARIES"])
        for file in sorted(root.glob("*.json")):
            with self.subTest(file=file.name):
                s=json.loads(file.read_text())
                original="Theory\n## Motivic material\nold motive\n## Extended melodic passages\nold passage\n## Recurring figuration\nfiguration retained"
                with patch.object(r,"summarize_melodic",return_value=s) as summarize:
                    detail, summary, warning=r.compose_melodic_report(original,"General", {"source":{"midi_sha256":s["source_id"]}},SimpleNamespace(source_id=s["source_id"]))
                self.assertFalse(warning)
                self.assertIn(r.HEADING,detail)
                self.assertNotIn("old motive",detail)
                self.assertIn("figuration retained",detail)
                self.assertIn(f"{s['supported_notes']:,} have supported",detail)
                self.assertIn("not verified formal",detail)
                self.assertIn("additional method",summary)
                self.assertIn(r.musical_observation(s), summary)
                passages = r._long_passages(s)
                self.assertTrue(all(p['note_count'] >= 5 for p in passages))
                self.assertLessEqual(len(passages), 5)
                self.assertEqual(passages, sorted(passages, key=lambda p: (-p['note_count'], -p['supported_fragments'], p['record_id'])))
                names = r._names(s)
                self.assertEqual(len(set(names.values())), len(names))
                self.assertTrue(all(name == ' '.join(name.split()) for name in names.values()))
                if file.stem == 'symphony':
                    self.assertIn('Related repeated-pitch figures', detail)
                summarize.assert_called_once()
                if os.environ.get("ML073_REPORT_OUTPUT"):
                    (Path(os.environ["ML073_REPORT_OUTPUT"])/(file.stem+".txt")).write_text(detail+"\n\nGENERAL SUMMARY\n"+summary)
        self.assertEqual(len(list(root.glob("*.json"))),4)

    def test_worker_uses_snapshot_without_lm_or_preparation(self):
        from midi_studio.ui import analysis_context as ctx
        prepared=ctx.PreparedAnalysis(("Detail",True,"Summary","{}",""), {})
        snapshot=object()
        with patch.object(ctx,"compose_melodic_report",return_value=("Expanded","Expanded summary","")) as compose, patch.object(ctx,"prepare_analysis") as prepare, patch.object(ctx,"generate_review") as lm:
            worker=ctx._ContextWorker("x.mid","db",prepared=prepared,mode="detail",melodic_snapshot=snapshot)
            worker.run()
            self.assertEqual(worker.result,("Expanded",True))
            self.assertEqual(worker.summary_text,"Expanded summary")
            self.assertEqual(worker.json_text,"{}")
            compose.assert_called_once_with("Detail","Summary",{},snapshot)
            prepare.assert_not_called(); lm.assert_not_called()
