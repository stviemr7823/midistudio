"""Regression protection for Audio equipment ownership."""

import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from midi_studio.audio import sf_inspect
from midi_studio.audio import dry_wav_cache

from midi_studio.engine import (
    sf_inspect as legacy_inspect,
    dry_wav_cache as legacy_cache,
)


class AudioPackageTests(unittest.TestCase):

    def test_soundfont_equipment_identity(self):

        for name in (
            "inspect_sf2",
            "inspect_dls",
            "inspect_bank",
            "load_soundfont_stack",
        ):

            with self.subTest(name=name):

                self.assertIs(
                    getattr(sf_inspect, name),
                    getattr(legacy_inspect, name),
                )

    def test_cache_class_identity(self):

        self.assertIs(
            dry_wav_cache.DryWavCache,
            legacy_cache.DryWavCache,
        )

    def test_empty_soundfont_stack(self):

        stack = sf_inspect.load_soundfont_stack([])

        self.assertEqual(stack.paths, [])
        self.assertEqual(stack.presets, {})

    def test_missing_soundfont(self):

        with tempfile.TemporaryDirectory() as d:

            missing = Path(d) / "missing.sf2"

            self.assertEqual(
                sf_inspect.inspect_bank(missing),
                [],
            )

    def test_cache_hit_and_miss(self):

        with tempfile.TemporaryDirectory() as d:

            root = Path(d)
            midi = root / "fixture.mid"
            midi.write_bytes(b"MIDI cache fixture")

            cache = dry_wav_cache.DryWavCache(
                root / "cache"
            )

            calls = []

            def render(path):

                calls.append(path)

                with wave.open(str(path), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(8000)
                    w.writeframes(b"\x00\x00" * 128)

            first, first_hit = cache.get_or_render(
                midi_path=midi,
                render_fn=render,
            )

            second, second_hit = cache.get_or_render(
                midi_path=midi,
                render_fn=render,
            )

            self.assertFalse(first_hit)
            self.assertTrue(second_hit)

            self.assertEqual(first, second)
            self.assertEqual(len(calls), 1)

            with wave.open(str(second), "rb") as w:

                self.assertEqual(w.getnframes(), 128)
                self.assertEqual(w.getframerate(), 8000)

    def test_cache_key_changes_with_source(self):

        with tempfile.TemporaryDirectory() as d:

            root = Path(d)
            midi = root / "fixture.mid"
            midi.write_bytes(b"original")

            cache = dry_wav_cache.DryWavCache(
                root / "cache"
            )

            first = cache.make_key(midi)

            midi.write_bytes(b"modified")

            second = cache.make_key(midi)

            self.assertNotEqual(first, second)

    def test_independent_audio_equipment(self):

        code = """
import sys

from midi_studio.audio.models import SynthConfig
from midi_studio.audio.sf_inspect import load_soundfont_stack
from midi_studio.audio.dry_wav_cache import DryWavCache
from midi_studio.audio.wav_io import read_wav_float64

unwanted = [
    name for name in sys.modules
    if name.startswith((
        "midi_studio.engine",
        "midi_studio.midi",
        "midi_studio.score",
        "midi_studio.ui",
        "midi_studio.render",
        "midi_studio.playback",
        "PySide",
        "PyQt",
        "music21",
    ))
    or name == "midi_studio.models"
]

assert not unwanted, unwanted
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


if __name__ == "__main__":
    unittest.main()
