"""Integration witnesses for qualified melodic channel measurements."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import mido

from midi_studio.engine.midi_reader import analyze_midi
from midi_studio.engine.melodic_measurement import (
    MelodicMeasurement,
    MelodicStatus,
    measure_melodic_motion,
)
from midi_studio.models import ChannelSummary


class MelodicIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.tmp = TemporaryDirectory(
            prefix="midistudio-melodic-integration-"
        )
        self.addCleanup(self.tmp.cleanup)

    def load(self, records):
        """Records: channel, pitch, onset, duration."""

        midi = mido.MidiFile(
            type=0,
            ticks_per_beat=480,
        )

        track = mido.MidiTrack()
        midi.tracks.append(track)

        events = []

        for channel, pitch, start, duration in records:
            events.append((
                start,
                mido.Message(
                    "note_on",
                    channel=channel,
                    note=pitch,
                    velocity=80,
                ),
            ))

            events.append((
                start + duration,
                mido.Message(
                    "note_off",
                    channel=channel,
                    note=pitch,
                    velocity=0,
                ),
            ))

        previous = 0

        for tick, message in sorted(
            events,
            key=lambda event: event[0],
        ):
            track.append(
                message.copy(time=tick - previous)
            )
            previous = tick

        track.append(mido.MetaMessage(
            "end_of_track",
            time=max(0, 3840 - previous),
        ))

        path = Path(self.tmp.name) / "melodic.mid"
        midi.save(path)

        return analyze_midi(path)

    def test_J01_monophonic_sequence(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 62, 480, 480),
            (0, 64, 960, 480),
            (0, 67, 1440, 480),
        ])

        summary = doc.channels[0]
        melodic = summary.melodic

        self.assertIsInstance(
            melodic, MelodicMeasurement
        )

        self.assertEqual(
            melodic.status,
            MelodicStatus.MEASURED,
        )

        self.assertEqual(melodic.interval_count, 3)
        self.assertEqual(melodic.stepwise_count, 2)
        self.assertEqual(melodic.leap_count, 1)

        self.assertAlmostEqual(
            melodic.mean_interval, 7 / 3
        )

        self.assertTrue(
            summary.activity.is_monophonic
        )

    def test_J02_chordal_abstention(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 64, 0, 480),
            (0, 67, 0, 480),
        ])

        summary = doc.channels[0]

        self.assertEqual(
            summary.melodic.status,
            MelodicStatus.POLYPHONIC,
        )

        self.assertIsNone(
            summary.melodic.mean_interval
        )

        self.assertEqual(
            summary.activity.peak_polyphony, 3
        )

        # Compatibility statistic remains available.
        self.assertEqual(summary.avg_interval, 3.5)

    def test_J03_nested_note_abstention(self):
        doc = self.load([
            (0, 60, 0, 960),
            (0, 64, 240, 240),
            (0, 67, 480, 240),
        ])

        summary = doc.channels[0]

        self.assertEqual(
            summary.melodic.status,
            MelodicStatus.POLYPHONIC,
        )

        self.assertEqual(
            summary.activity.peak_polyphony, 2
        )

        self.assertEqual(summary.avg_interval, 3.5)

    def test_J04_repeated_pitch_measurement(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 60, 480, 480),
            (0, 60, 960, 480),
        ])

        melodic = doc.channels[0].melodic

        self.assertTrue(melodic.available)
        self.assertEqual(melodic.mean_interval, 0.0)
        self.assertEqual(melodic.repeated_count, 2)
        self.assertEqual(melodic.repeated_fraction, 1.0)

        self.assertEqual(doc.errors, [])

    def test_J05_percussion_exclusion(self):
        doc = self.load([
            (9, 36, 0, 120),
            (9, 38, 480, 120),
            (9, 42, 960, 120),
        ])

        summary = doc.channels[9]

        self.assertTrue(summary.is_percussion)

        self.assertEqual(
            summary.melodic.status,
            MelodicStatus.PERCUSSION,
        )

        self.assertIsNone(
            summary.melodic.mean_interval
        )

        self.assertEqual(
            summary.activity.note_count, 3
        )

    def test_J06_single_note_insufficient(self):
        doc = self.load([
            (0, 60, 0, 1920),
        ])

        melodic = doc.channels[0].melodic

        self.assertEqual(
            melodic.status,
            MelodicStatus.INSUFFICIENT,
        )

        self.assertIsNone(melodic.mean_interval)
        self.assertEqual(melodic.note_count, 1)

    def test_J07_zero_duration_exclusion(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 84, 240, 0),
            (0, 62, 480, 480),
        ])

        summary = doc.channels[0]
        melodic = summary.melodic

        self.assertEqual(summary.note_count, 3)
        self.assertEqual(melodic.note_count, 2)

        self.assertEqual(
            melodic.excluded_zero_duration_count, 1
        )

        self.assertTrue(melodic.available)
        self.assertEqual(melodic.mean_interval, 2.0)

        self.assertEqual(
            summary.activity.zero_duration_count, 1
        )

    def test_J08_channel_independence(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 62, 480, 480),
            (0, 64, 960, 480),

            (1, 72, 0, 960),
            (1, 76, 0, 960),

            (9, 36, 0, 120),
            (9, 38, 480, 120),
        ])

        self.assertEqual(
            doc.channels[0].melodic.status,
            MelodicStatus.MEASURED,
        )

        self.assertEqual(
            doc.channels[1].melodic.status,
            MelodicStatus.POLYPHONIC,
        )

        self.assertEqual(
            doc.channels[9].melodic.status,
            MelodicStatus.PERCUSSION,
        )

        self.assertEqual(
            doc.channels[0].melodic.mean_interval,
            2.0,
        )

    def test_J09_fifo_overlap_abstention(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 60, 240, 480),
        ])

        summary = doc.channels[0]

        self.assertEqual(doc.total_notes, 2)

        self.assertEqual(
            summary.melodic.status,
            MelodicStatus.POLYPHONIC,
        )

        self.assertEqual(
            summary.activity.peak_polyphony, 2
        )

    def test_J10_measurement_parity(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 62, 480, 480),

            (1, 64, 0, 960),
            (1, 67, 240, 240),

            (2, 72, 960, 480),

            (9, 36, 0, 120),
            (9, 42, 480, 120),
        ])

        for channel, summary in doc.channels.items():
            expected = measure_melodic_motion(
                doc.notes[
                    doc.notes["channel"] == channel
                ],
                is_percussion=summary.is_percussion,
            )

            self.assertEqual(
                summary.melodic, expected
            )

            self.assertEqual(
                summary.melodic.note_count
                + summary.melodic.excluded_zero_duration_count,
                summary.note_count,
            )

    def test_J11_empty_document(self):
        doc = self.load([])

        self.assertEqual(doc.channels, {})
        self.assertEqual(doc.total_notes, 0)

    def test_J12_legacy_summary(self):
        summary = ChannelSummary(channel=0)

        self.assertIsNone(summary.activity)
        self.assertIsNone(summary.melodic)
        self.assertEqual(summary.avg_interval, 0.0)


if __name__ == "__main__":
    unittest.main()
