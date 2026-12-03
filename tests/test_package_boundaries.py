"""Regression protection for canonical package boundaries."""

import subprocess
import sys
import unittest

from pathlib import Path


class PackageBoundaryTests(unittest.TestCase):

    def probe(self, code):

        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
        )

        self.assertEqual(
            result.returncode, 0,
            result.stdout + result.stderr,
        )

    def test_document_identity(self):

        from midi_studio.models import MidiDocument
        from midi_studio.score.models import (
            MidiDocument as Canonical,
        )

        self.assertIs(MidiDocument, Canonical)

    def test_document_defaults(self):

        from midi_studio.score.models import MidiDocument

        def make_document():
            return MidiDocument(
                filepath=Path("fixture.mid"),
                raw_midi=None,
                format=1,
                ticks_per_beat=480,
                duration_seconds=0.0,
                duration_bars=0,
            )

        first = make_document()
        second = make_document()

        first.errors.append("fixture")
        first.dynamic_range["test"] = 1.0

        self.assertEqual(second.errors, [])
        self.assertEqual(second.dynamic_range, {})
        self.assertEqual(len(second.notes), 0)

        self.assertIsNot(first.notes, second.notes)
        self.assertIsNot(first.channels, second.channels)

    def test_diagnostic_identity(self):

        from midi_studio import diagnostics as canonical
        from midi_studio.engine import diagnostics as legacy

        self.assertIs(
            canonical.Diagnostic,
            legacy.Diagnostic,
        )

        self.assertIs(
            canonical.coalesce_diagnostics,
            legacy.coalesce_diagnostics,
        )

    def test_document_annotation_resolution(self):

        from typing import get_type_hints
        from midi_studio.score.models import (
            MidiDocument,
            ChannelSummary,
        )

        hints = get_type_hints(MidiDocument)

        self.assertEqual(
            hints["channels"],
            dict[int, ChannelSummary],
        )

    def test_midi_independence(self):

        self.probe("""
import sys
from midi_studio.midi.source import extract_midi
from midi_studio.midi.gm_spec import instrument_name

unexpected = [
    m for m in sys.modules
    if m.startswith((
        "midi_studio.score",
        "midi_studio.audio",
        "midi_studio.engine",
        "midi_studio.ui",
        "PySide",
        "PyQt",
    ))
    or m == "midi_studio.models"
]

assert not unexpected, unexpected
""")

    def test_score_independence(self):

        self.probe("""
import sys
from midi_studio.score.analysis import analyze_source
from midi_studio.score.playability import run_playability
from midi_studio.score.models import MidiDocument

unexpected = [
    m for m in sys.modules
    if m.startswith((
        "midi_studio.audio",
        "midi_studio.engine",
        "midi_studio.ui",
        "midi_studio.render",
        "midi_studio.playback",
        "PySide",
        "PyQt",
    ))
    or m == "midi_studio.models"
]

assert not unexpected, unexpected
""")

    def test_audio_independence(self):

        self.probe("""
import sys
from midi_studio.audio.models import SynthConfig
from midi_studio.audio.sf_inspect import load_soundfont_stack
from midi_studio.audio.dry_wav_cache import DryWavCache
from midi_studio.audio.wav_io import read_wav_float64
from midi_studio.audio.acoustic_measurement import measure_waveform

unexpected = [
    m for m in sys.modules
    if m.startswith((
        "midi_studio.midi",
        "midi_studio.score",
        "midi_studio.engine",
        "midi_studio.ui",
        "PySide",
        "PyQt",
    ))
    or m == "midi_studio.models"
]

assert not unexpected, unexpected
""")


if __name__ == "__main__":
    unittest.main()
