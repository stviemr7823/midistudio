"""Regression protection for Score package consolidation."""

import importlib
import subprocess
import sys
import unittest


class ScorePackageTests(unittest.TestCase):

    def test_legacy_equipment_identity(self):

        equipment = {
            "note_activity": (
                "NoteActivity",
                "measure_note_activity",
                "measure_channel_activity",
            ),
            "melodic_measurement": (
                "MelodicMeasurement",
                "MelodicStatus",
                "measure_melodic_motion",
            ),
            "instrument_profiles": (
                "InstrumentProfile",
                "InstrumentRegistry",
                "load_instrument_registry",
            ),
            "playability": (
                "run_playability",
            ),
        }

        for module, names in equipment.items():

            canonical = importlib.import_module(
                f"midi_studio.score.{module}"
            )

            legacy = importlib.import_module(
                f"midi_studio.engine.{module}"
            )

            for name in names:

                with self.subTest(
                    module=module,
                    name=name,
                ):

                    self.assertIs(
                        getattr(canonical, name),
                        getattr(legacy, name),
                    )

    def test_bundled_profile_resource(self):

        from midi_studio.score.instrument_profiles import (
            load_instrument_registry,
        )

        registry = load_instrument_registry()

        self.assertTrue(registry.profiles)

    def test_independent_measurement_equipment(self):

        code = """
import sys

from midi_studio.score.note_activity import NoteActivity
from midi_studio.score.melodic_measurement import MelodicMeasurement
from midi_studio.score.instrument_profiles import load_instrument_registry
from midi_studio.score.models import ChannelSummary

assert load_instrument_registry().profiles

unwanted = [
    name for name in sys.modules
    if name.startswith((
        "midi_studio.engine",
        "midi_studio.audio",
        "midi_studio.ui",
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

    def test_headless_analysis_and_playability(self):

        code = """
import sys

from midi_studio.score.analysis import analyze_source
from midi_studio.score.playability import run_playability

unwanted = [
    name for name in sys.modules
    if name.startswith((
        "PySide",
        "PyQt",
        "music21",
        "midi_studio.ui",
        "midi_studio.render",
        "midi_studio.playback",
    ))
    or name in {
        "midi_studio.engine.midi_reader",
        "midi_studio.engine.midi_brief",
        "midi_studio.engine.note_activity",
        "midi_studio.engine.melodic_measurement",
        "midi_studio.engine.instrument_profiles",
        "midi_studio.engine.playability",
    }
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
