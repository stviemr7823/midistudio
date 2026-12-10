import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from midi_studio.engine import melodic_briefing as m
from midi_studio.engine.briefing_review import review_preparation, MELODIC_INSTRUCTIONS

class MelodicBriefingTests(unittest.TestCase):
    def test_reference_projections_and_provider(self):
        for path in sorted(Path(os.environ["ML07_SUMMARIES"]).glob("*.json")):
            with self.subTest(path=path.name):
                s = json.loads(path.read_text())
                prep = {"summary":"local", "briefing":{"format":"musical-briefing-v2"}}
                snapshot = SimpleNamespace(source_id=s["source_id"])
                with patch.object(m,"summarize_melodic",return_value=s):
                    enriched = m.augment_preparation(prep,{"source":{"midi_sha256":s["source_id"]}},snapshot)
                self.assertNotIn("melodic_evidence",prep["briefing"])
                data = enriched["briefing"]["melodic_evidence"]
                self.assertEqual(data["supported"],s["supported_notes"])
                self.assertEqual(data["possible"],s["possible_notes"])
                self.assertLessEqual(len(m.encoded({"melodic_evidence":data})),m.MAX_BYTES)
                self.assertTrue(data["examples"])
                provider=Mock(return_value="Musical review")
                self.assertEqual(review_preparation(enriched,provider=provider).origin,"lm")
                provider.assert_called_once()
                args,kw=provider.call_args
                self.assertEqual(json.loads(args[0].split("\n\n",1)[1])["melodic_evidence"],data)
                self.assertIn(MELODIC_INSTRUCTIONS,kw["instructions"])
                Path(os.environ["ML07_OUTPUT"],path.name).write_text(json.dumps(data,indent=2))
    def test_unavailable_stale_and_failure(self):
        prep={"briefing":{}}
        e={"source":{"midi_sha256":"a"}}
        with patch.object(m,"summarize_melodic",side_effect=ValueError("bad")) as mock:
            self.assertIs(m.augment_preparation(prep,e,None),prep)
            self.assertIs(m.augment_preparation(prep,e,SimpleNamespace(source_id="b")),prep)
            mock.assert_not_called()
            self.assertIs(m.augment_preparation(prep,e,SimpleNamespace(source_id="a")),prep)
            mock.assert_called_once()
