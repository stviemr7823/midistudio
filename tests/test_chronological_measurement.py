"""Regression tests for onset-ordered channel measurements."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import mido

from midi_studio.engine.midi_reader import analyze_midi


class ChronologicalMeasurementTests(unittest.TestCase):

    def setUp(self):
        self.tmp = TemporaryDirectory(
            prefix="midistudio-chronology-"
        )
        self.addCleanup(self.tmp.cleanup)

    def load(self, tracks):
        midi = mido.MidiFile(
            type=0 if len(tracks) == 1 else 1,
            ticks_per_beat=480,
        )

        for events in tracks:
            track = mido.MidiTrack()
            midi.tracks.append(track)

            previous = 0

            for tick, kind, pitch, velocity, channel in sorted(
                events, key=lambda item: item[0]
            ):
                track.append(mido.Message(
                    kind,
                    note=pitch,
                    velocity=velocity,
                    channel=channel,
                    time=tick - previous,
                ))

                previous = tick

        path = Path(self.tmp.name) / "chronology.mid"
        midi.save(path)

        return analyze_midi(path)

    def test_M01_sequential_control(self):
        doc = self.load([[
            (0, "note_on", 60, 80, 0),
            (480, "note_off", 60, 0, 0),
            (480, "note_on", 64, 80, 0),
            (960, "note_off", 64, 0, 0),
            (960, "note_on", 67, 80, 0),
            (1440, "note_off", 67, 0, 0),
        ]])

        self.assertEqual(
            doc.channels[0].avg_interval, 3.5
        )

    def test_M02_nested_notes(self):
        doc = self.load([[
            (0, "note_on", 60, 80, 0),
            (240, "note_on", 64, 80, 0),
            (480, "note_off", 64, 0, 0),
            (480, "note_on", 67, 80, 0),
            (720, "note_off", 67, 0, 0),
            (960, "note_off", 60, 0, 0),
        ]])

        self.assertEqual(
            doc.channels[0].avg_interval, 3.5
        )

    def test_M03_release_order(self):
        doc = self.load([[
            (0, "note_on", 60, 80, 0),
            (240, "note_on", 62, 80, 0),
            (480, "note_off", 62, 0, 0),
            (480, "note_on", 72, 80, 0),
            (720, "note_off", 72, 0, 0),
            (960, "note_off", 60, 0, 0),
        ]])

        self.assertEqual(
            doc.channels[0].avg_interval, 6.0
        )

    def test_M04_cross_track_chronology(self):
        doc = self.load([
            [
                (960, "note_on", 72, 80, 0),
                (1440, "note_off", 72, 0, 0),
            ],
            [
                (0, "note_on", 60, 80, 0),
                (240, "note_off", 60, 0, 0),
                (480, "note_on", 62, 80, 0),
                (720, "note_off", 62, 0, 0),
            ],
        ])

        self.assertEqual(
            doc.channels[0].avg_interval, 6.0
        )

    def test_M05_track_order_invariance(self):
        first = [
            (960, "note_on", 72, 80, 0),
            (1440, "note_off", 72, 0, 0),
        ]

        second = [
            (0, "note_on", 60, 80, 0),
            (240, "note_off", 60, 0, 0),
            (480, "note_on", 62, 80, 0),
            (720, "note_off", 62, 0, 0),
        ]

        a = self.load([first, second])
        b = self.load([second, first])

        self.assertEqual(
            a.channels[0].avg_interval,
            b.channels[0].avg_interval,
        )

        self.assertEqual(
            a.notes.tolist(), b.notes.tolist()
        )

    def test_M06_channel_isolation(self):
        doc = self.load([[
            (0, "note_on", 60, 60, 0),
            (120, "note_on", 72, 90, 1),
            (240, "note_off", 60, 0, 0),
            (360, "note_off", 72, 0, 1),
            (480, "note_on", 62, 80, 0),
            (600, "note_on", 84, 100, 1),
            (720, "note_off", 62, 0, 0),
            (840, "note_off", 84, 0, 1),
        ]])

        self.assertEqual(
            doc.channels[0].avg_interval, 2.0
        )
        self.assertEqual(
            doc.channels[1].avg_interval, 12.0
        )
        self.assertEqual(
            doc.channels[0].avg_velocity, 70.0
        )
        self.assertEqual(
            doc.channels[1].avg_velocity, 95.0
        )

    def test_M07_statistical_conservation(self):
        doc = self.load([[
            (0, "note_on", 60, 40, 0),
            (240, "note_on", 64, 80, 0),
            (480, "note_off", 64, 0, 0),
            (720, "note_on", 72, 120, 0),
            (960, "note_off", 72, 0, 0),
            (1200, "note_off", 60, 0, 0),
        ]])

        summary = doc.channels[0]

        self.assertEqual(doc.total_notes, 3)
        self.assertEqual(summary.note_count, 3)
        self.assertEqual(summary.pitch_min, 60)
        self.assertEqual(summary.pitch_max, 72)
        self.assertEqual(summary.avg_velocity, 80.0)
        self.assertEqual(summary.avg_interval, 6.0)

        self.assertEqual(
            doc.dynamic_range,
            {
                "min": 40.0,
                "max": 120.0,
                "avg": 80.0,
                "range": 80.0,
            },
        )

    def test_M08_simultaneous_pitch_order(self):
        # Establish deterministic ordering, without
        # interpreting a chord as melodic motion.
        a = self.load([[
            (0, "note_on", 67, 80, 0),
            (0, "note_on", 60, 80, 0),
            (0, "note_on", 64, 80, 0),
            (480, "note_off", 60, 0, 0),
            (480, "note_off", 67, 0, 0),
            (480, "note_off", 64, 0, 0),
        ]])

        b = self.load([[
            (0, "note_on", 60, 80, 0),
            (0, "note_on", 64, 80, 0),
            (0, "note_on", 67, 80, 0),
            (480, "note_off", 67, 0, 0),
            (480, "note_off", 64, 0, 0),
            (480, "note_off", 60, 0, 0),
        ]])

        self.assertEqual(
            list(a.notes["pitch"]),
            [60, 64, 67],
        )

        self.assertEqual(
            a.channels[0].avg_interval,
            b.channels[0].avg_interval,
        )

    def test_M09_empty_document(self):
        doc = self.load([[]])

        self.assertEqual(doc.total_notes, 0)
        self.assertEqual(doc.channels, {})
        self.assertEqual(doc.dynamic_range, {})


if __name__ == "__main__":
    unittest.main()
