"""Integration witnesses for symbolic note activity."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import mido

from midi_studio.engine.midi_reader import analyze_midi
from midi_studio.engine.note_activity import (
    NoteActivity,
    measure_note_activity,
    measure_channel_activity,
)
from midi_studio.models import ChannelSummary, MidiDocument


class ActivityIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.tmp = TemporaryDirectory(
            prefix="midistudio-activity-integration-"
        )
        self.addCleanup(self.tmp.cleanup)

    def load(self, records, total_ticks=1920, tempo=500000):
        """Build a fixture from channel, pitch, onset, duration."""

        midi = mido.MidiFile(
            type=0,
            ticks_per_beat=480,
        )

        track = mido.MidiTrack()
        midi.tracks.append(track)

        track.append(mido.MetaMessage(
            "set_tempo",
            tempo=tempo,
            time=0,
        ))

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
            events, key=lambda item: item[0]
        ):
            track.append(
                message.copy(time=tick - previous)
            )
            previous = tick

        track.append(mido.MetaMessage(
            "end_of_track",
            time=max(0, total_ticks - previous),
        ))

        path = Path(self.tmp.name) / "activity.mid"
        midi.save(path)

        return analyze_midi(path)

    def test_I01_monophonic_channel(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 62, 480, 480),
            (0, 64, 960, 480),
        ])

        activity = doc.channels[0].activity

        self.assertIsInstance(activity, NoteActivity)
        self.assertEqual(activity.note_count, 3)
        self.assertEqual(activity.peak_polyphony, 1)
        self.assertEqual(activity.mean_polyphony, 1.0)
        self.assertEqual(activity.active_ticks, 1440)
        self.assertTrue(activity.is_monophonic)

        self.assertEqual(doc.activity, activity)

    def test_I02_chordal_channel(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 64, 0, 480),
            (0, 67, 0, 480),
        ])

        activity = doc.channels[0].activity

        self.assertEqual(activity.peak_polyphony, 3)
        self.assertEqual(activity.mean_polyphony, 3.0)
        self.assertEqual(activity.polyphonic_fraction, 1.0)
        self.assertEqual(activity.onset_group_count, 1)
        self.assertFalse(activity.is_monophonic)

    def test_I03_nested_activity(self):
        doc = self.load([
            (0, 60, 0, 960),
            (0, 64, 240, 240),
            (0, 67, 480, 240),
        ])

        activity = doc.activity

        self.assertEqual(activity.peak_polyphony, 2)
        self.assertEqual(activity.mean_polyphony, 1.5)
        self.assertEqual(activity.active_ticks, 960)
        self.assertEqual(activity.polyphonic_ticks, 480)

    def test_I04_combined_channel_activity(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 62, 480, 480),
            (1, 64, 0, 960),
            (1, 67, 0, 960),
        ])

        self.assertEqual(
            doc.channels[0].activity.peak_polyphony, 1
        )
        self.assertEqual(
            doc.channels[1].activity.peak_polyphony, 2
        )
        self.assertEqual(doc.activity.peak_polyphony, 3)
        self.assertEqual(doc.activity.mean_polyphony, 3.0)

    def test_I05_nonconcurrent_channel_peaks(self):
        # Individual channel peaks cannot simply be summed.
        doc = self.load([
            (0, 60, 0, 480),
            (0, 64, 0, 480),
            (1, 67, 480, 480),
            (1, 71, 480, 480),
        ])

        self.assertEqual(
            doc.channels[0].activity.peak_polyphony, 2
        )
        self.assertEqual(
            doc.channels[1].activity.peak_polyphony, 2
        )
        self.assertEqual(doc.activity.peak_polyphony, 2)
        self.assertEqual(doc.activity.mean_polyphony, 2.0)

    def test_I06_fifo_overlap_preserved(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 60, 240, 480),
        ])

        self.assertEqual(doc.total_notes, 2)
        self.assertEqual(doc.activity.note_count, 2)
        self.assertEqual(doc.activity.peak_polyphony, 2)
        self.assertEqual(doc.activity.note_ticks, 960)
        self.assertEqual(doc.activity.polyphonic_ticks, 240)

        self.assertTrue(any(
            error.startswith("overlapping_note_on:")
            for error in doc.errors
        ))

    def test_I07_zero_duration_preservation(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 64, 240, 0),
        ])

        activity = doc.activity

        self.assertEqual(activity.note_count, 2)
        self.assertEqual(activity.zero_duration_count, 1)
        self.assertEqual(activity.positive_duration_count, 1)
        self.assertEqual(activity.peak_polyphony, 1)
        self.assertEqual(activity.active_ticks, 480)

    def test_I08_empty_document(self):
        doc = self.load([])

        self.assertEqual(doc.total_notes, 0)
        self.assertEqual(doc.channels, {})
        self.assertEqual(doc.activity, NoteActivity())
        self.assertFalse(doc.activity.is_monophonic)

    def test_I09_measurement_conservation(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 64, 240, 480),
            (1, 67, 480, 960),
            (9, 36, 0, 120),
            (9, 38, 480, 120),
        ])

        self.assertEqual(
            doc.activity,
            measure_note_activity(doc.notes),
        )

        expected = measure_channel_activity(doc.notes)

        for channel, summary in doc.channels.items():
            self.assertEqual(
                summary.activity,
                expected[channel],
            )

            self.assertEqual(
                summary.note_count,
                summary.activity.note_count,
            )

        self.assertEqual(
            doc.activity.note_count,
            sum(
                s.activity.note_count
                for s in doc.channels.values()
            ),
        )

        self.assertEqual(
            doc.activity.note_ticks,
            sum(
                s.activity.note_ticks
                for s in doc.channels.values()
            ),
        )

    def test_I10_legacy_model_compatibility(self):
        channel = ChannelSummary(channel=0)

        doc = MidiDocument(
            filepath=Path("legacy.mid"),
            raw_midi=None,
            format=0,
            ticks_per_beat=480,
            duration_seconds=0.0,
            duration_bars=1,
        )

        self.assertIsNone(channel.activity)
        self.assertIsNone(doc.activity)


if __name__ == "__main__":
    unittest.main()
