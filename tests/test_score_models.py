"""Regression tests for Score model ownership."""

import subprocess
import sys
import unittest

from midi_studio import models as legacy
from midi_studio.score import models as score


class ScoreModelTests(unittest.TestCase):

    def test_legacy_class_identity(self):

        self.assertIs(
            score.ChannelSummary,
            legacy.ChannelSummary,
        )

        self.assertIs(
            score.SectionSummary,
            legacy.SectionSummary,
        )

    def test_channel_display_name(self):

        channel = score.ChannelSummary(channel=0)

        self.assertEqual(
            channel.display_name, "Channel 1"
        )

        channel.gm_name = "Flute"

        self.assertEqual(
            channel.display_name, "Flute"
        )

        channel.sf_name = "Orchestral Flute"

        self.assertEqual(
            channel.display_name,
            "Orchestral Flute",
        )

    def test_measurement_defaults(self):

        channel = score.ChannelSummary(channel=0)

        self.assertEqual(channel.note_count, 0)
        self.assertEqual(channel.avg_velocity, 0.0)
        self.assertEqual(channel.avg_interval, 0.0)
        self.assertIsNone(channel.activity)
        self.assertIsNone(channel.melodic)
        self.assertFalse(channel.is_percussion)
        self.assertFalse(channel.patch_missing)

    def test_section_mutable_defaults(self):

        def make_section():

            return score.SectionSummary(
                section_id="A",
                bars="1-4",
                bar_start=1,
                total_notes=8,
                avg_velocity=80.0,
                pitch_min=60,
                pitch_max=72,
            )

        first = make_section()
        second = make_section()

        first.tracks["Flute"] = 8

        self.assertEqual(second.tracks, {})

    def test_independent_score_model_import(self):

        code = """
import sys

from midi_studio.score.models import (
    ChannelSummary,
    SectionSummary,
)

for name in (
    "midi_studio.models",
    "midi_studio.audio.models",
    "midi_studio.midi.source",
    "midi_studio.score.analysis",
    "midi_studio.engine.midi_reader",
    "midi_studio.engine.midi_brief",
    "music21",
):
    assert name not in sys.modules, name

assert not any(
    name.startswith(("PySide", "PyQt"))
    for name in sys.modules
)

assert ChannelSummary(channel=1).display_name == "Channel 2"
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

    def test_independent_registry_import(self):

        code = """
import sys

from midi_studio.engine.instrument_profiles import (
    load_instrument_registry,
)

registry = load_instrument_registry()

assert registry.profiles

assert "midi_studio.models" not in sys.modules
assert "midi_studio.audio.models" not in sys.modules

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


if __name__ == "__main__":
    unittest.main()
