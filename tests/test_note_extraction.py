"""Deterministic MIDI note extraction regression witnesses."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import mido

from midi_studio.engine.midi_reader import analyze_midi


def on(tick, pitch, velocity=80, channel=0):
    return tick, mido.Message(
        "note_on",
        channel=channel,
        note=pitch,
        velocity=velocity,
    )


def off(tick, pitch, channel=0):
    return tick, mido.Message(
        "note_off",
        channel=channel,
        note=pitch,
        velocity=0,
    )


def meta(tick, kind, **kwargs):
    return tick, mido.MetaMessage(kind, **kwargs)


class NoteExtractionTests(unittest.TestCase):

    def setUp(self):
        self.tmp = TemporaryDirectory(
            prefix="midistudio-extraction-"
        )
        self.addCleanup(self.tmp.cleanup)

    def load(self, tracks, total_ticks=1920):
        midi = mido.MidiFile(
            type=0 if len(tracks) == 1 else 1,
            ticks_per_beat=480,
        )

        for events in tracks:
            track = mido.MidiTrack()
            midi.tracks.append(track)

            previous = 0

            for tick, msg in sorted(
                events, key=lambda item: item[0]
            ):
                track.append(
                    msg.copy(time=tick - previous)
                )
                previous = tick

            track.append(mido.MetaMessage(
                "end_of_track",
                time=max(0, total_ticks - previous),
            ))

        path = Path(self.tmp.name) / "notes.mid"
        midi.save(path)

        return analyze_midi(path)

    def records(self, doc):
        return sorted(
            (
                int(note["channel"]),
                int(note["pitch"]),
                int(note["velocity"]),
                int(note["start_tick"]),
                int(note["duration_ticks"]),
            )
            for note in doc.notes
        )

    def assert_records(self, doc, expected):
        self.assertEqual(
            self.records(doc),
            sorted(expected),
        )
        self.assertEqual(
            doc.total_notes,
            len(expected),
        )
        self.assertEqual(
            sum(s.note_count for s in doc.channels.values()),
            len(expected),
        )

    def anomaly_count(self, doc, kind):
        return sum(
            item.startswith(kind + ":")
            for item in doc.errors
        )

    def test_N01_sequential(self):
        doc = self.load([[
            on(0, 60),
            off(480, 60),
            on(480, 64),
            off(960, 64),
            on(960, 67),
            off(1440, 67),
        ]])

        self.assert_records(doc, [
            (0, 60, 80, 0, 480),
            (0, 64, 80, 480, 480),
            (0, 67, 80, 960, 480),
        ])
        self.assertEqual(doc.errors, [])

    def test_N02_zero_velocity_termination(self):
        doc = self.load([[
            on(0, 60, 75),
            on(480, 60, 0),
        ]])

        self.assert_records(doc, [
            (0, 60, 75, 0, 480),
        ])
        self.assertEqual(doc.errors, [])

    def test_N03_chord(self):
        doc = self.load([[
            on(0, 60),
            on(0, 64),
            on(0, 67),
            off(480, 60),
            off(480, 64),
            off(480, 67),
        ]])

        self.assert_records(doc, [
            (0, 60, 80, 0, 480),
            (0, 64, 80, 0, 480),
            (0, 67, 80, 0, 480),
        ])
        self.assertEqual(doc.errors, [])

    def test_N04_fifo_overlap(self):
        doc = self.load([[
            on(0, 60, 70),
            on(240, 60, 90),
            off(480, 60),
            off(720, 60),
        ]])

        self.assert_records(doc, [
            (0, 60, 70, 0, 480),
            (0, 60, 90, 240, 480),
        ])

        self.assertEqual(
            self.anomaly_count(
                doc, "overlapping_note_on"
            ), 1
        )
        self.assertEqual(len(doc.errors), 1)

    def test_N05_nested_notes(self):
        doc = self.load([[
            on(0, 60),
            on(240, 64),
            off(480, 64),
            on(480, 67),
            off(720, 67),
            off(960, 60),
        ]])

        self.assert_records(doc, [
            (0, 60, 80, 0, 960),
            (0, 64, 80, 240, 240),
            (0, 67, 80, 480, 240),
        ])
        self.assertEqual(doc.errors, [])

    def test_N06_release_order(self):
        doc = self.load([[
            on(0, 60),
            on(240, 62),
            off(480, 62),
            on(480, 72),
            off(720, 72),
            off(960, 60),
        ]])

        self.assertEqual(
            list(doc.notes["start_tick"]),
            [0, 240, 480],
        )
        self.assertEqual(doc.errors, [])

    def test_N07_independent_channels(self):
        doc = self.load([[
            on(0, 60, 70, channel=0),
            on(0, 60, 90, channel=1),
            off(480, 60, channel=0),
            off(960, 60, channel=1),
        ]])

        self.assert_records(doc, [
            (0, 60, 70, 0, 480),
            (1, 60, 90, 0, 960),
        ])
        self.assertEqual(doc.errors, [])

    def test_N08_multiple_tracks(self):
        doc = self.load([
            [
                on(960, 72),
                off(1440, 72),
            ],
            [
                on(0, 60),
                off(240, 60),
                on(480, 62),
                off(720, 62),
            ],
        ])

        self.assert_records(doc, [
            (0, 60, 80, 0, 240),
            (0, 62, 80, 480, 240),
            (0, 72, 80, 960, 480),
        ])
        self.assertEqual(doc.errors, [])

    def test_N09_unmatched_onset(self):
        doc = self.load([[
            on(0, 60),
            on(480, 64),
            off(960, 64),
        ]])

        self.assert_records(doc, [
            (0, 64, 80, 480, 480),
        ])

        self.assertEqual(
            self.anomaly_count(
                doc, "unmatched_note_on"
            ), 1
        )

    def test_N10_unmatched_termination(self):
        doc = self.load([[
            off(0, 60),
            on(480, 64),
            off(960, 64),
        ]])

        self.assert_records(doc, [
            (0, 64, 80, 480, 480),
        ])

        self.assertEqual(
            self.anomaly_count(
                doc, "unmatched_note_off"
            ), 1
        )

    def test_N11_zero_duration(self):
        doc = self.load([[
            on(480, 60),
            off(480, 60),
        ]])

        self.assert_records(doc, [
            (0, 60, 80, 480, 0),
        ])

        self.assertEqual(
            float(doc.notes[0]["duration_sec"]),
            0.0,
        )

        self.assertEqual(
            self.anomaly_count(
                doc, "zero_duration_note"
            ), 1
        )

    def test_N12_tempo_meter_preservation(self):
        doc = self.load([[
            meta(
                0, "time_signature",
                numerator=4,
                denominator=4,
            ),
            meta(
                0, "set_tempo",
                tempo=500000,
            ),
            on(960, 60),
            meta(
                1920, "time_signature",
                numerator=3,
                denominator=4,
            ),
            meta(
                1920, "set_tempo",
                tempo=1000000,
            ),
            off(2880, 60),
        ]], total_ticks=3360)

        self.assert_records(doc, [
            (0, 60, 80, 960, 1920),
        ])

        note = doc.notes[0]

        self.assertAlmostEqual(
            float(note["start_sec"]), 1.0
        )
        self.assertAlmostEqual(
            float(note["duration_sec"]), 3.0
        )
        self.assertEqual(int(note["bar"]), 0)
        self.assertEqual(doc.errors, [])

    def test_N13_submillisecond_duration(self):
        doc = self.load([[
            meta(
                0, "set_tempo",
                tempo=240000,
            ),
            on(0, 60),
            off(1, 60),
        ]])

        self.assert_records(doc, [
            (0, 60, 80, 0, 1),
        ])

        self.assertAlmostEqual(
            float(doc.notes[0]["duration_sec"]),
            0.0005,
            places=10,
        )
        self.assertEqual(doc.errors, [])

    def test_N14_triple_fifo_overlap(self):
        doc = self.load([[
            on(0, 60, 70),
            on(120, 60, 80),
            on(240, 60, 90),
            off(360, 60),
            on(480, 60, 0),
            off(600, 60),
        ]])

        self.assert_records(doc, [
            (0, 60, 70, 0, 360),
            (0, 60, 80, 120, 360),
            (0, 60, 90, 240, 360),
        ])

        self.assertEqual(
            self.anomaly_count(
                doc, "overlapping_note_on"
            ), 2
        )
        self.assertEqual(len(doc.errors), 2)


if __name__ == "__main__":
    unittest.main()
