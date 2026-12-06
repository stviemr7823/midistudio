"""Review transport tests: no network or real credentials."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from midi_studio.engine.lm_review import (
    MAX_REPORT_BYTES,
    ReviewError,
    generate_review,
)


class LMReviewTests(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

        root = Path(self.directory.name)

        self.config = root / "models.json"
        self.env = root / ".env"
        self.boot = root / "boot.txt"

        self.config.write_text(json.dumps({
            "models": {
                "openai": {
                    "provider": "openai",
                    "model": "test-model",
                    "base_url": "https://example.invalid/v1",
                    "api_key_env": "MIDISTUDIO_TEST_KEY",
                    "timeout": 30,
                    "options": {
                        "max_completion_tokens": 2000,
                    },
                }
            }
        }))

        self.env.write_text(
            'MIDISTUDIO_TEST_KEY="test-credential"\n'
        )

        self.boot.write_text("Review the musical evidence.")

        self.env_patch = patch.dict(os.environ, {}, clear=True)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

        self.post_patch = patch(
            "midi_studio.engine.lm_review.requests.post"
        )

        self.post = self.post_patch.start()
        self.addCleanup(self.post_patch.stop)

        self.response = self.post.return_value
        self.response.status_code = 200
        self.response.json.return_value = {
            "choices": [{
                "message": {
                    "content": "A musical review."
                },
                "finish_reason": "stop",
            }]
        }

    def review(self, report="Analytical evidence."):
        return generate_review(
            report,
            config_path=self.config,
            env_path=self.env,
            boot_path=self.boot,
        )

    def test_request_and_response(self):
        self.assertEqual(self.review(), "A musical review.")
        self.post.assert_called_once()

        args, kw = self.post.call_args

        self.assertEqual(
            args[0],
            "https://example.invalid/v1/chat/completions",
        )

        self.assertEqual(
            kw["headers"]["Authorization"],
            "Bearer test-credential",
        )

        self.assertEqual(kw["json"]["model"], "test-model")

        self.assertEqual(
            kw["json"]["messages"],
            [
                {
                    "role": "system",
                    "content": "Review the musical evidence.",
                },
                {
                    "role": "user",
                    "content": "Analytical evidence.",
                },
            ],
        )

        self.assertEqual(
            kw["json"]["max_completion_tokens"], 2000
        )
        self.assertEqual(kw["timeout"], (10.0, 30.0))
        self.assertFalse(kw["allow_redirects"])

    def test_explicit_instructions(self):
        self.boot.unlink()
        result = generate_review("Compact briefing", config_path=self.config,
                                 env_path=self.env, boot_path=self.boot,
                                 instructions="Musical instructions")
        self.assertEqual(result, "A musical review.")
        self.assertEqual(self.post.call_args.kwargs["json"]["messages"][0]["content"], "Musical instructions")

    def test_missing_credential(self):
        self.env.unlink()

        with self.assertRaises(ReviewError):
            self.review()

        self.post.assert_not_called()

    def test_environment_credential(self):
        os.environ["MIDISTUDIO_TEST_KEY"] = "alternate"
        self.review()

        self.assertEqual(
            self.post.call_args.kwargs["headers"]["Authorization"],
            "Bearer alternate",
        )

    def test_invalid_configuration(self):
        self.config.write_text("{}")

        with self.assertRaises(ReviewError):
            self.review()

        self.post.assert_not_called()

    def test_empty_report(self):
        with self.assertRaises(ReviewError):
            self.review("  ")

        self.post.assert_not_called()

    def test_oversized_report(self):
        with self.assertRaises(ReviewError):
            self.review("x" * (MAX_REPORT_BYTES + 1))

        self.post.assert_not_called()

    def test_timeout(self):
        self.post.side_effect = requests.Timeout("private detail")

        with self.assertRaisesRegex(ReviewError, "timed out"):
            self.review()

    def test_connection_failure(self):
        self.post.side_effect = requests.ConnectionError(
            "private detail"
        )

        with self.assertRaisesRegex(ReviewError, "unavailable"):
            self.review()

    def test_http_failure(self):
        self.response.status_code = 401

        with self.assertRaisesRegex(ReviewError, "HTTP 401"):
            self.review()

        self.response.json.assert_not_called()

    def test_invalid_response(self):
        self.response.json.return_value = {"choices": []}

        with self.assertRaises(ReviewError):
            self.review()

    def test_empty_response(self):
        self.response.json.return_value = {
            "choices": [{
                "message": {"content": " "}
            }]
        }

        with self.assertRaises(ReviewError):
            self.review()

    def test_truncated_response(self):
        self.response.json.return_value["choices"][0][
            "finish_reason"
        ] = "length"

        with self.assertRaisesRegex(ReviewError, "budget"):
            self.review()


if __name__ == "__main__":
    unittest.main()
