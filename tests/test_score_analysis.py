"""Regression protection for independent Score analysis."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mido
import numpy as np

from midi_studio.midi.source import extract_midi
from midi_studio.score.analysis import analyze_source
from midi_studio.engine.midi_reader import analyze_midi


class ScoreAnalysisTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.path = Path(self.temp.name) / "fixture.mid"

        mid = mido.MidiFile(ticks_per_beat=480)
        track = mido.MidiTrack()
        mid.tracks.append(track)

        track.append(mido.Message(
            "program_change", program=73,
        ))

        for pitch in (60, 62, 64):

            track.append(mido.Message(
                "note_on",
                note=pitch,
                velocity=80,
                time=0,
            ))

            track.append(mido.Message(
                "note_off",
                note=pitch,
                time=480,
            ))

        mid.save(self.path)

    def test_independent_measurements(self):
        source = extract_midi(self.path)
        doc = analyze_source(source)

        self.assertEqual(doc.total_notes, 3)

        channel = doc.channels[0]

        self.assertEqual(channel.note_count, 3)
        self.assertEqual(channel.pitch_min, 60)
        self.assertEqual(channel.pitch_max, 64)
        self.assertEqual(channel.avg_velocity, 80.0)
        self.assertEqual(channel.velocity_min, 80)
        self.assertEqual(channel.velocity_max, 80)
        self.assertEqual(channel.program, 73)

        self.assertIsNotNone(channel.activity)
        self.assertIsNotNone(channel.melodic)

        self.assertTrue(doc.form_observations)

    def test_source_objects_reused(self):
        source = extract_midi(self.path)
        doc = analyze_source(source)

        self.assertIs(doc.notes, source.notes)
        self.assertIs(doc.raw_midi, source.raw_midi)
        self.assertIs(doc.measure_map, source.measure_map)

    def test_analysis_requires_no_source_file(self):
        source = extract_midi(self.path)

        self.path.unlink()

        doc = analyze_source(source)

        self.assertEqual(doc.total_notes, 3)

    def test_reader_measurement_parity(self):
        source = extract_midi(self.path)

        independent = analyze_source(source)
        coordinated = analyze_midi(self.path)

        np.testing.assert_array_equal(
            independent.notes, coordinated.notes,
        )

        for name in (
            "total_notes",
            "note_density",
            "dynamic_range",
            "duration_seconds",
            "duration_bars",
            "channels",
            "sections",
            "activity",
            "form_observations",
        ):
            with self.subTest(field=name):

                self.assertEqual(
                    getattr(independent, name),
                    getattr(coordinated, name),
                )

        self.assertTrue(coordinated.brief_text)

    def test_analysis_omits_presentation(self):
        source = extract_midi(self.path)

        with patch(
            "midi_studio.engine.midi_brief.to_brief",
            side_effect=AssertionError(
                "Unexpected brief construction"
            ),
        ):
            doc = analyze_source(source)

        self.assertFalse(doc.brief_text)

    def test_headless_score_import(self):
        code = """
import sys
from midi_studio.score.analysis import analyze_source

assert not any(
    name.startswith(("PySide", "PyQt"))
    for name in sys.modules
)

assert "midi_studio.engine.midi_reader" not in sys.modules
assert "midi_studio.engine.midi_brief" not in sys.modules
assert "music21" not in sys.modules
"""

        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
        )

        self.assertEqual(
            result.returncode,
            0,
            result.stdout + result.stderr,
        )

    def test_legacy_reader_delegates(self):
        with patch(
            "midi_studio.engine.midi_reader.analyze_source",
            wraps=analyze_source,
        ) as delegated:

            doc = analyze_midi(self.path)

        delegated.assert_called_once()

        self.assertEqual(doc.total_notes, 3)
        self.assertTrue(doc.brief_text)


    def test_channel_velocity_extrema(self):
        midi = mido.MidiFile(type=1, ticks_per_beat=480)

        for channel, velocities in (
            (2, [1, 64, 127]),
            (6, [30, 60, 90]),
        ):
            track = midi.add_track()

            for velocity in velocities:
                track.append(mido.Message(
                    "note_on",
                    channel=channel,
                    note=60,
                    velocity=velocity,
                    time=0,
                ))
                track.append(mido.Message(
                    "note_on",
                    channel=channel,
                    note=60,
                    velocity=0,
                    time=480,
                ))

        midi.save(self.path)
        doc = analyze_midi(self.path)

        self.assertEqual(set(doc.channels), {2, 6})
        self.assertEqual(doc.total_notes, 6)

        first = doc.channels[2]
        second = doc.channels[6]

        self.assertEqual(first.velocity_min, 1)
        self.assertEqual(first.velocity_max, 127)
        self.assertEqual(first.avg_velocity, 64.0)

        self.assertEqual(second.velocity_min, 30)
        self.assertEqual(second.velocity_max, 90)
        self.assertEqual(second.avg_velocity, 60.0)

        self.assertEqual(doc.dynamic_range["min"], 1)
        self.assertEqual(doc.dynamic_range["max"], 127)
        self.assertEqual(doc.dynamic_range["range"], 126)
        self.assertEqual(doc.dynamic_range["avg"], 62.0)

    def test_velocity_and_polyphony_independence(self):
        midi = mido.MidiFile(type=0, ticks_per_beat=480)
        track = midi.add_track()

        for pitch, velocity in (
            (60, 40),
            (64, 80),
            (67, 120),
        ):
            track.append(mido.Message(
                "note_on",
                channel=3,
                note=pitch,
                velocity=velocity,
                time=0,
            ))

        for index, pitch in enumerate((60, 64, 67)):
            track.append(mido.Message(
                "note_off",
                channel=3,
                note=pitch,
                velocity=127,
                time=480 if index == 0 else 0,
            ))

        midi.save(self.path)
        doc = analyze_midi(self.path)
        channel = doc.channels[3]

        self.assertEqual(doc.total_notes, 3)
        self.assertEqual(channel.velocity_min, 40)
        self.assertEqual(channel.velocity_max, 120)
        self.assertEqual(channel.avg_velocity, 80.0)

        self.assertEqual(channel.activity.peak_polyphony, 3)
        self.assertEqual(channel.activity.mean_polyphony, 3.0)

        self.assertEqual(doc.activity.peak_polyphony, 3)
        self.assertEqual(doc.activity.mean_polyphony, 3.0)

    def test_empty_document_velocity_statistics(self):
        midi = mido.MidiFile(type=0)
        midi.add_track()
        midi.save(self.path)

        doc = analyze_midi(self.path)

        self.assertEqual(doc.total_notes, 0)
        self.assertEqual(doc.channels, {})
        self.assertEqual(doc.dynamic_range, {})
        self.assertEqual(doc.activity.peak_polyphony, 0)


if __name__ == "__main__":
    unittest.main()
