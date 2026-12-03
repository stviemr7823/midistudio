"""Regression witnesses for melodic coverage reporting."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import mido

from midi_studio.engine.midi_reader import analyze_midi
from midi_studio.engine.melodic_measurement import MelodicStatus


class MelodicCoverageBriefTests(unittest.TestCase):

    def setUp(self):
        self.tmp = TemporaryDirectory(
            prefix="midistudio-coverage-"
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
            events, key=lambda item: item[0]
        ):
            track.append(
                message.copy(time=tick - previous)
            )
            previous = tick

        track.append(mido.MetaMessage(
            "end_of_track",
            time=max(0, 3840 - previous),
        ))

        path = Path(self.tmp.name) / "coverage.mid"
        midi.save(path)

        return analyze_midi(path)

    def test_C01_complete_coverage(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 62, 480, 480),
            (0, 64, 960, 480),
            (0, 65, 1440, 480),
        ])

        brief = doc.brief_text

        self.assertIn(
            "Complete qualified melodic measurement.",
            brief,
        )

        self.assertIn(
            "Qualified pitch transitions: 3/3 (100.0%)",
            brief,
        )

        self.assertIn(
            "Note coverage: 4/4 (100.0%)",
            brief,
        )

        self.assertIn(
            "Qualified runs: 1, longest 4 notes",
            brief,
        )

    def test_C02_partial_coverage(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 62, 480, 480),
            (0, 64, 960, 480),
            (0, 65, 1440, 480),
            (0, 69, 1440, 480),
        ])

        brief = doc.brief_text

        self.assertEqual(
            doc.channels[0].melodic.status,
            MelodicStatus.PARTIAL,
        )

        self.assertIn(
            "Partial melodic measurement",
            brief,
        )

        self.assertIn(
            "Qualified pitch transitions: 2/3 (66.7%)",
            brief,
        )

        self.assertIn(
            "Note coverage: 3/5 (60.0%)",
            brief,
        )

        self.assertIn(
            "Notes involved in overlaps: 2/5",
            brief,
        )

        self.assertNotIn(
            "Complete qualified melodic measurement.",
            brief,
        )

    def test_C03_multiple_runs(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 62, 480, 480),
            (0, 64, 960, 480),

            (0, 65, 1440, 480),
            (0, 69, 1440, 480),

            (0, 72, 1920, 480),
            (0, 71, 2400, 480),
            (0, 69, 2880, 480),
        ])

        brief = doc.brief_text

        self.assertIn(
            "Qualified runs: 2, longest 3 notes",
            brief,
        )

        self.assertIn(
            "Qualified pitch transitions: 4/6 (66.7%)",
            brief,
        )

        self.assertIn(
            "Note coverage: 6/8 (75.0%)",
            brief,
        )

    def test_C04_single_chord_no_denominator(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 64, 0, 480),
            (0, 67, 0, 480),
        ])

        brief = doc.brief_text

        self.assertIn(
            "No consecutive onset-group transitions.",
            brief,
        )

        self.assertIn(
            "Melodic measurement withheld",
            brief,
        )

        self.assertNotIn("0/0", brief)

        self.assertNotIn(
            "Melodic intervals:", brief
        )

    def test_C05_polyphonic_zero_coverage(self):
        doc = self.load([
            (0, 60, 0, 960),
            (0, 64, 240, 240),
            (0, 67, 480, 240),
        ])

        brief = doc.brief_text

        self.assertIn(
            "Qualified pitch transitions: 0/2 (0.0%)",
            brief,
        )

        self.assertIn(
            "Notes involved in overlaps: 3/3",
            brief,
        )

        self.assertNotIn(
            "Melodic intervals:", brief
        )

    def test_C06_percussion_no_coverage(self):
        doc = self.load([
            (9, 36, 0, 120),
            (9, 38, 480, 120),
        ])

        brief = doc.brief_text

        self.assertIn(
            "Melodic pitch analysis not applicable.",
            brief,
        )

        self.assertNotIn("Note coverage:", brief)

        self.assertNotIn(
            "Qualified pitch transitions:", brief
        )

    def test_C07_single_note_insufficient(self):
        doc = self.load([
            (0, 60, 0, 480),
        ])

        self.assertIn(
            "Insufficient melodic evidence.",
            doc.brief_text,
        )

        self.assertNotIn(
            "Note coverage:", doc.brief_text
        )

    def test_C08_zero_duration_denominator(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 84, 240, 0),
            (0, 62, 480, 480),
        ])

        brief = doc.brief_text

        self.assertIn(
            "Note coverage: 2/2 (100.0%)",
            brief,
        )

        self.assertIn(
            "Zero-duration notes excluded "
            "from melodic measurement: 1",
            brief,
        )

    def test_C09_partial_repeated_pitches(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 60, 480, 480),
            (0, 60, 960, 480),

            (0, 64, 1440, 480),
            (0, 67, 1440, 480),
        ])

        brief = doc.brief_text

        self.assertIn(
            "Partial melodic measurement", brief
        )

        self.assertIn(
            "mean 0.00 st, maximum 0 st",
            brief,
        )

        self.assertIn("100.0% repeated", brief)

    def test_C10_coverage_matches_measurement(self):
        doc = self.load([
            (0, 60, 0, 480),
            (0, 62, 480, 480),
            (0, 64, 960, 480),
            (0, 65, 1440, 480),
            (0, 69, 1440, 480),
        ])

        m = doc.channels[0].melodic

        expected_transitions = (
            f"Qualified pitch transitions: "
            f"{m.interval_count}/"
            f"{m.candidate_transition_count} "
            f"({m.transition_coverage:.1%})"
        )

        expected_notes = (
            f"Note coverage: "
            f"{m.participating_note_count}/"
            f"{m.note_count} "
            f"({m.note_coverage:.1%})"
        )

        self.assertIn(
            expected_transitions,
            doc.brief_text,
        )

        self.assertIn(
            expected_notes,
            doc.brief_text,
        )


if __name__ == "__main__":
    unittest.main()
