"""Regression tests for Audio model ownership."""

import subprocess
import sys
import unittest
from dataclasses import asdict
from pathlib import Path

from midi_studio import models as legacy
from midi_studio.audio import models as audio


class AudioModelTests(unittest.TestCase):

    def test_legacy_object_identity(self):
        for name in (
            "PresetEntry",
            "SoundFontStack",
            "ReverbConfig",
            "ChorusConfig",
            "SynthConfig",
            "RenderOptions",
        ):
            with self.subTest(name=name):
                self.assertIs(
                    getattr(audio, name),
                    getattr(legacy, name),
                )

    def test_soundfont_resolution(self):
        fallback = audio.PresetEntry(
            bank=0,
            program=73,
            name="Flute",
            source_path=Path("general.sf2"),
        )

        exact = audio.PresetEntry(
            bank=2,
            program=73,
            name="Alternate Flute",
            source_path=Path("alternate.sf2"),
        )

        stack = audio.SoundFontStack(
            presets={
                (0, 73): fallback,
                (2, 73): exact,
            },
        )

        self.assertIs(
            stack.resolve(2, 73), exact
        )

        self.assertIs(
            stack.resolve(4, 73), fallback
        )

        self.assertIsNone(
            stack.resolve(4, 99)
        )

    def test_synthesis_defaults(self):
        config = audio.SynthConfig()

        self.assertEqual(
            config.sample_rate, 44100
        )

        self.assertEqual(config.gain, 0.2)
        self.assertEqual(config.polyphony, 256)

        self.assertIsInstance(
            config.reverb, audio.ReverbConfig
        )

        self.assertIsInstance(
            config.chorus, audio.ChorusConfig
        )

        self.assertEqual(
            asdict(config.reverb),
            {
                "enabled": True,
                "room_size": 0.2,
                "damping": 0.0,
                "width": 0.5,
                "level": 0.9,
            },
        )

        self.assertEqual(
            asdict(config.chorus),
            {
                "enabled": True,
                "voices": 3,
                "level": 2.0,
                "speed_hz": 0.3,
                "depth_ms": 8.0,
            },
        )

    def test_independent_mutable_defaults(self):
        first = audio.SynthConfig()
        second = audio.SynthConfig()

        first.soundfonts.append("fixture.sf2")
        first.reverb.enabled = False
        first.chorus.enabled = False

        self.assertEqual(second.soundfonts, [])
        self.assertTrue(second.reverb.enabled)
        self.assertTrue(second.chorus.enabled)

        a = audio.SoundFontStack()
        b = audio.SoundFontStack()

        a.paths.append(Path("fixture.sf2"))

        self.assertEqual(b.paths, [])

    def test_render_defaults(self):
        options = audio.RenderOptions()

        self.assertEqual(options.file_type, "wav")
        self.assertEqual(options.sample_format, "s16")
        self.assertEqual(options.endian, "auto")
        self.assertFalse(options.verbose)
        self.assertEqual(options.extra_args, "")

    def test_independent_audio_model_import(self):
        code = """
import sys
from midi_studio.audio.models import SynthConfig

for name in (
    "numpy",
    "mido",
    "music21",
    "midi_studio.models",
    "midi_studio.midi.source",
    "midi_studio.score.analysis",
):
    assert name not in sys.modules, name

assert not any(
    name.startswith(("PySide", "PyQt"))
    for name in sys.modules
)

assert SynthConfig().sample_rate == 44100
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
