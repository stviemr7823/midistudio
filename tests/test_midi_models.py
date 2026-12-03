"""Regression tests for MIDI source model ownership."""

import subprocess
import sys
import unittest

import numpy as np

from midi_studio import models as legacy
from midi_studio.midi import models as source


class MidiModelTests(unittest.TestCase):

    def test_legacy_object_identity(self):
        for name in (
            "NOTE_DTYPE",
            "empty_notes_array",
            "NoteEvent",
            "TempoPoint",
            "TimeSig",
            "KeySig",
        ):
            with self.subTest(name=name):
                self.assertIs(
                    getattr(source, name),
                    getattr(legacy, name),
                )

    def test_note_dtype_preserved(self):
        dtype = source.NOTE_DTYPE

        self.assertEqual(
            dtype.names,
            (
                "channel",
                "pitch",
                "velocity",
                "start_tick",
                "duration_ticks",
                "start_sec",
                "duration_sec",
                "bar",
            ),
        )

        self.assertEqual(
            dtype["channel"], np.dtype(np.uint8)
        )

        self.assertEqual(
            dtype["start_tick"], np.dtype(np.int64)
        )

        self.assertEqual(
            dtype["start_sec"], np.dtype(np.float64)
        )

        self.assertEqual(dtype.itemsize, 39)

    def test_empty_document_notes(self):
        from pathlib import Path

        doc = legacy.MidiDocument(
            filepath=Path("fixture.mid"),
            raw_midi=None,
            format=1,
            ticks_per_beat=480,
            duration_seconds=0.0,
            duration_bars=0,
        )

        self.assertEqual(len(doc.notes), 0)

        self.assertEqual(
            doc.notes.dtype,
            source.NOTE_DTYPE,
        )

    def test_time_signature_behavior(self):
        value = source.TimeSig(
            tick=0,
            beat=0.0,
            numerator=6,
            denominator=8,
        )

        self.assertEqual(value.signature, "6/8")

    def test_independent_source_import(self):
        code = """
import sys

from midi_studio.midi.source import extract_midi
from midi_studio.midi.models import NOTE_DTYPE

for module in (
    "midi_studio.models",
    "midi_studio.engine.note_activity",
    "midi_studio.engine.melodic_measurement",
    "midi_studio.score.analysis",
):
    assert module not in sys.modules, module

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
