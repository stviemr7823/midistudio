import json
import unittest
from unittest.mock import Mock
from midi_studio.engine.briefing_review import review_preparation, INSTRUCTIONS
from midi_studio.engine.lm_review import ReviewError

class BriefingReviewTests(unittest.TestCase):
    def setUp(self):
        self.prep = {"briefing":{"format":"musical-briefing-v2","observations":[{"text":"staccato"}]}, "summary":"Local summary", "evidence":{"private_witness":"NOT SENT"}}
        self.provider = Mock(return_value=" Musical assessment. ")
    def run_review(self):
        return review_preparation(self.prep, provider=self.provider)
    def test_success(self):
        result = self.run_review()
        self.assertEqual((result.origin,result.text), ("lm","Musical assessment."))
        self.provider.assert_called_once()
        args, kw = self.provider.call_args
        self.assertEqual(json.loads(args[0].split("\n\n",1)[1]),self.prep["briefing"])
        self.assertEqual(kw["instructions"], INSTRUCTIONS)
        self.assertNotIn("NOT SENT",args[0])
    def test_provider_failures(self):
        for message in ("Review request timed out.","API credential unavailable.","Review service unavailable.","Review exceeded its completion budget."):
            with self.subTest(message=message):
                self.provider.reset_mock()
                self.provider.side_effect=ReviewError(message)
                result=self.run_review()
                self.assertEqual((result.origin,result.text,result.warning),("deterministic","Local summary",message))
                self.provider.assert_called_once()
    def test_empty_response(self):
        self.provider.return_value=" "
        self.assertEqual(self.run_review().origin,"deterministic")
    def test_unexpected_failure(self):
        self.provider.side_effect=RuntimeError("secret")
        self.assertNotIn("secret",self.run_review().warning)
    def test_incompatible_format(self):
        self.prep["briefing"]["format"]="old"
        self.assertEqual(self.run_review().origin,"deterministic")
        self.provider.assert_not_called()
    def test_invalid_json(self):
        self.prep["briefing"]["bad"]=float("nan")
        self.assertEqual(self.run_review().origin,"deterministic")
        self.provider.assert_not_called()
    def test_missing_summary(self):
        del self.prep["summary"]
        with self.assertRaises(ValueError): self.run_review()
        self.provider.assert_not_called()
