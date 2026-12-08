"""Regression protection for the MIDI extraction boundary."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mido
import numpy as np

from midi_studio.midi.source import (
    extract_midi,
    extract_midi_bytes,
    tick_to_seconds,
)

from midi_studio.engine.midi_reader import (
    analyze_midi,
)


class MidiSourceTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.path = Path(self.temp.name) / "fixture.mid"

        mid = mido.MidiFile(
            type=1,
            ticks_per_beat=480,
        )

        conductor = mido.MidiTrack()
        mid.tracks.append(conductor)

        conductor.append(
            mido.MetaMessage(
                "set_tempo",
                tempo=500000,
                time=0,
            )
        )

        conductor.append(
            mido.MetaMessage(
                "time_signature",
                numerator=4,
                denominator=4,
                time=0,
            )
        )

        conductor.append(
            mido.MetaMessage(
                "set_tempo",
                tempo=1000000,
                time=480,
            )
        )

        track = mido.MidiTrack()
        mid.tracks.append(track)

        track.append(
            mido.Message(
                "program_change",
                channel=0,
                program=73,
                time=0,
            )
        )

        track.append(
            mido.Message(
                "note_on",
                note=60,
                velocity=80,
                time=0,
            )
        )

        track.append(
            mido.Message(
                "note_off",
                note=60,
                velocity=0,
                time=960,
            )
        )

        mid.save(self.path)

    def test_byte_extraction_equivalence(self):
        expected = extract_midi(self.path)
        data = self.path.read_bytes()
        self.path.unlink()
        actual = extract_midi_bytes(data, name=self.path)
        for field in expected.__dataclass_fields__:
            if field == "notes":
                np.testing.assert_array_equal(actual.notes, expected.notes)
            elif field == "raw_midi":
                self.assertEqual(actual.raw_midi.tracks, expected.raw_midi.tracks)
            else:
                self.assertEqual(getattr(actual, field), getattr(expected, field), field)

    def test_extraction_chronology(self):
        source = extract_midi(self.path)

        self.assertEqual(source.ticks_per_beat, 480)
        self.assertEqual(len(source.notes), 1)

        note = source.notes[0]

        self.assertEqual(int(note["start_tick"]), 0)
        self.assertEqual(int(note["duration_ticks"]), 960)

        self.assertAlmostEqual(
            float(note["duration_sec"]),
            1.5,
        )

        self.assertEqual(source.channel_programs[0], 73)

        self.assertEqual(source.errors, [])

    def test_source_matches_document(self):
        source = extract_midi(self.path)
        doc = analyze_midi(self.path)

        np.testing.assert_array_equal(
            source.notes, doc.notes,
        )

        self.assertEqual(
            source.duration_seconds,
            doc.duration_seconds,
        )

        self.assertEqual(
            source.duration_bars,
            doc.duration_bars,
        )

        self.assertEqual(
            source.tempo_map, doc.tempo_map,
        )

        self.assertEqual(
            source.errors, doc.errors,
        )

    def test_reader_reuses_source_objects(self):
        source = extract_midi(self.path)

        with patch(
            "midi_studio.engine.midi_reader.extract_midi",
            return_value=source,
        ):
            doc = analyze_midi(self.path)

        self.assertIs(doc.notes, source.notes)

        self.assertIs(
            doc.raw_midi, source.raw_midi
        )

        self.assertIs(
            doc.measure_map, source.measure_map
        )

    def test_source_does_not_perform_measurements(self):
        with (
            patch(
                "midi_studio.engine.note_activity.measure_note_activity",
                side_effect=AssertionError(
                    "Unexpected activity measurement"
                ),
            ),
            patch(
                "midi_studio.engine.melodic_measurement.measure_melodic_motion",
                side_effect=AssertionError(
                    "Unexpected melodic measurement"
                ),
            ),
        ):
            source = extract_midi(self.path)

        self.assertEqual(len(source.notes), 1)

    def test_legacy_tempo_import(self):
        from midi_studio.engine.midi_reader import (
            tick_to_seconds as legacy,
        )

        self.assertIs(legacy, tick_to_seconds)

    def test_original_file_preserved(self):
        before = self.path.read_bytes()

        extract_midi(self.path)
        analyze_midi(self.path)

        self.assertEqual(
            before, self.path.read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
