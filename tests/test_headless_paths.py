"""Regression tests for explicit filesystem ownership."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from midi_studio.engine.instrument_profiles import (
    load_instrument_registry,
)

from midi_studio.engine.dry_wav_cache import (
    DryWavCache,
)


class HeadlessPathTests(unittest.TestCase):

    def test_headless_imports(self):
        code = """
import sys
from midi_studio.engine import instrument_profiles
from midi_studio.engine import dry_wav_cache

assert not any(
    name.startswith(("PySide", "PyQt"))
    for name in sys.modules
)
"""
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
        )

        self.assertEqual(
            result.returncode, 0,
            result.stdout + result.stderr,
        )

    def test_bundled_profiles_without_user_override(self):
        with tempfile.TemporaryDirectory() as d:
            bundled = Path(d) / "instruments.json"

            bundled.write_text(json.dumps({
                "flute": {
                    "label": "Flute",
                    "gm_programs": [73],
                    "name_aliases": ["flute"],
                    "range_hard": [60, 96],
                },
            }))

            registry = load_instrument_registry(
                bundled_path=bundled,
            )

            profile = registry.get("flute")

            self.assertIsNotNone(profile)
            self.assertEqual(profile.label, "Flute")
            self.assertEqual(
                profile.range_hard, (60, 96)
            )

    def test_explicit_user_profile_merge(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            bundled = root / "bundled.json"
            user = root / "user.json"

            bundled.write_text(json.dumps({
                "flute": {
                    "label": "Flute",
                    "gm_programs": [73],
                    "range_hard": [60, 96],
                }
            }))

            user.write_text(json.dumps({
                "flute": {
                    "label": "Custom Flute",
                }
            }))

            registry = load_instrument_registry(
                bundled_path=bundled,
                user_path=user,
            )

            profile = registry.get("flute")

            self.assertEqual(
                profile.label, "Custom Flute"
            )

            self.assertEqual(
                profile.range_hard, (60, 96)
            )

            self.assertEqual(
                profile.gm_programs, [73]
            )

    def test_explicit_cache_directory(self):
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d) / "cache"

            cache = DryWavCache(directory)

            self.assertEqual(
                cache.cache_dir, directory
            )

            self.assertTrue(directory.is_dir())

            self.assertEqual(
                cache.path_for_key("example"),
                directory / "example.wav",
            )

    def test_cache_requires_directory(self):
        with self.assertRaises(TypeError):
            DryWavCache()


if __name__ == "__main__":
    unittest.main()
