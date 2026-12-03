"""Regression protection for MIDI package consolidation."""

import subprocess
import sys
import unittest

from midi_studio.midi import measure_map, gm_spec
from midi_studio.engine import (
    measure_map as legacy_measure,
    gm_spec as legacy_gm,
)


class MidiPackageTests(unittest.TestCase):

    def test_measure_map_identity(self):

        for name in (
            "Measure",
            "MeasureMap",
            "build_measure_map",
        ):
            with self.subTest(name=name):

                self.assertIs(
                    getattr(measure_map, name),
                    getattr(legacy_measure, name),
                )

    def test_gm_reference_identity(self):

        for name in (
            "GM_INSTRUMENTS",
            "instrument_name",
            "instrument_family",
            "is_percussion_channel",
            "midi_note_name",
        ):
            with self.subTest(name=name):

                self.assertIs(
                    getattr(gm_spec, name),
                    getattr(legacy_gm, name),
                )

    def test_complete_gm_program_reference(self):

        self.assertEqual(
            set(gm_spec.GM_INSTRUMENTS),
            set(range(128)),
        )

        self.assertEqual(
            gm_spec.instrument_name(73),
            "Flute",
        )

        self.assertEqual(
            gm_spec.midi_note_name(60),
            "C4",
        )

    def test_independent_midi_package(self):

        code = """
import sys

from midi_studio.midi.source import extract_midi
from midi_studio.midi.measure_map import MeasureMap
from midi_studio.midi.gm_spec import instrument_name

unwanted = [
    name for name in sys.modules
    if name.startswith((
        "midi_studio.engine",
        "midi_studio.score",
        "midi_studio.audio",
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
