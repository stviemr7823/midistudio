"""Evidence-based musical brief regression witnesses."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import mido

from midi_studio.engine.gm_spec import midi_note_name
from midi_studio.engine.midi_reader import analyze_midi
from midi_studio.engine.midi_brief import to_brief


class MusicalBriefTests(unittest.TestCase):

    def setUp(self):
        self.tmp = TemporaryDirectory(
            prefix="midistudio-brief-"
        )
        self.addCleanup(self.tmp.cleanup)

    def load(self, records, extra_events=()):
        """Records: channel, pitch, onset, duration, velocity."""

        midi = mido.MidiFile(
            type=0,
            ticks_per_beat=480,
        )

        track = mido.MidiTrack()
        midi.tracks.append(track)

        events = list(extra_events)

        for channel, pitch, start, duration, velocity in records:
            events.append((
                start,
                mido.Message(
                    "note_on",
                    channel=channel,
                    note=pitch,
                    velocity=velocity,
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

        path = Path(self.tmp.name) / "brief.mid"
        midi.save(path)

        return analyze_midi(path)

    def test_B01_monophonic_distribution(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
            (0, 62, 480, 480, 80),
            (0, 62, 960, 480, 80),
            (0, 64, 1440, 480, 80),
            (0, 72, 1920, 480, 80),
            (0, 70, 2400, 480, 80),
        ])

        brief = doc.brief_text

        self.assertIn(
            "mean 2.80 st, maximum 8 st",
            brief,
        )

        self.assertIn(
            "60.0% steps, 20.0% repeated, 20.0% leaps",
            brief,
        )

        self.assertIn(
            "3 ascending, 1 descending, 1 repeated",
            brief,
        )

    def test_B02_chordal_abstention(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
            (0, 64, 0, 480, 80),
            (0, 67, 0, 480, 80),
        ])

        brief = doc.brief_text

        self.assertIn(
            "Melodic measurement withheld",
            brief,
        )

        self.assertIn(
            "Peak simultaneous notes: 3",
            brief,
        )

        self.assertIn(
            "Mean active polyphony: 3.00",
            brief,
        )

        self.assertNotIn("conjunct", brief.lower())
        self.assertNotIn("disjunct", brief.lower())
        self.assertNotIn("Melodic intervals:", brief)

    def test_B03_percussion_not_melodic(self):
        doc = self.load([
            (9, 36, 0, 120, 80),
            (9, 38, 480, 120, 90),
            (9, 42, 960, 120, 70),
        ])

        brief = doc.brief_text

        self.assertIn(
            "3 percussion note events",
            brief,
        )

        self.assertIn(
            "Melodic pitch analysis not applicable",
            brief,
        )

        self.assertNotIn("Melodic intervals:", brief)
        self.assertNotIn("register", brief.lower())
        self.assertNotIn("span 6 st", brief)

    def test_B04_velocity_not_dynamics(self):
        doc = self.load([
            (0, 60, 0, 480, 30),
            (0, 62, 480, 480, 120),
        ])

        brief = doc.brief_text

        self.assertIn("MIDI VELOCITY", brief)

        self.assertIn(
            "Minimum 30, maximum 120, "
            "mean 75, span 90",
            brief,
        )

        for unsupported in (
            "fortissimo",
            "mezzo-forte",
            "mezzo-piano",
            "expressive contrast",
            "wide dynamic range",
        ):
            self.assertNotIn(
                unsupported, brief.lower()
            )

    def test_B05_channels_not_voices(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
            (1, 60, 0, 480, 80),
        ])

        brief = doc.brief_text

        self.assertIn(
            "2 active MIDI channel(s)",
            brief,
        )

        for unsupported in (
            "two voices",
            "melody and accompaniment likely",
            "chamber texture",
            "orchestral texture",
        ):
            self.assertNotIn(
                unsupported, brief.lower()
            )

    def test_B06_sections_not_musical_form(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
        ])

        brief = doc.brief_text

        self.assertIn(
            "ANALYTICAL SECTIONS", brief
        )

        self.assertIn(
            "musical form has not been inferred",
            brief,
        )

        self.assertNotIn("\nFORM —", brief)

    def test_B07_section_percussion_excluded(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
            (0, 64, 480, 480, 80),
            (9, 36, 0, 120, 80),
            (9, 81, 480, 120, 80),
        ])

        section_text = doc.brief_text.split(
            "ANALYTICAL SECTIONS", 1
        )[1].split("\nOBSERVATIONS", 1)[0]

        expected = (
            f"{midi_note_name(60)}–"
            f"{midi_note_name(64)}"
        )

        self.assertIn(expected, section_text)

        self.assertNotIn(
            f"{midi_note_name(36)}–"
            f"{midi_note_name(81)}",
            section_text,
        )

    def test_B08_percussion_only_section(self):
        doc = self.load([
            (9, 36, 0, 120, 80),
            (9, 42, 480, 120, 80),
        ])

        section_text = doc.brief_text.split(
            "ANALYTICAL SECTIONS", 1
        )[1]

        self.assertNotIn(
            f"{midi_note_name(36)}–"
            f"{midi_note_name(42)}",
            section_text,
        )

    def test_B09_tempo_variation_not_rubato(self):
        events = [
            (
                i * 240,
                mido.MetaMessage(
                    "set_tempo",
                    tempo=400000 + i * 20000,
                ),
            )
            for i in range(8)
        ]

        doc = self.load([
            (0, 60, 0, 1920, 80),
        ], extra_events=events)

        brief = doc.brief_text

        self.assertIn("Variable", brief)
        self.assertIn("distinct values", brief)
        self.assertNotIn("rubato", brief.lower())

        for unsupported in (
            "largo",
            "adagio",
            "allegro",
            "presto territory",
        ):
            self.assertNotIn(
                unsupported, brief.lower()
            )

    def test_B10_multiple_key_signatures(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
            (0, 67, 1920, 480, 80),
        ], extra_events=[
            (
                0,
                mido.MetaMessage(
                    "key_signature", key="C"
                ),
            ),
            (
                1920,
                mido.MetaMessage(
                    "key_signature", key="G"
                ),
            ),
        ])

        self.assertIn(
            "Key signatures:", doc.brief_text
        )

        self.assertNotIn(
            "modulatory",
            doc.brief_text.lower(),
        )

    def test_B11_document_activity(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
            (1, 64, 0, 480, 80),
            (1, 67, 0, 480, 80),
        ])

        activity = doc.brief_text.split(
            "SYMBOLIC NOTE ACTIVITY", 1
        )[1]

        self.assertIn(
            "Peak simultaneous notes: 3",
            activity,
        )

        self.assertIn(
            "Mean active polyphony: 3.00",
            activity,
        )

        self.assertIn(
            "Polyphonic activity: 100.0%",
            activity,
        )

    def test_B12_single_note_insufficient(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
        ])

        self.assertIn(
            "Insufficient melodic evidence",
            doc.brief_text,
        )

        self.assertNotIn(
            "Melodic intervals:",
            doc.brief_text,
        )

    def test_B13_repeated_pitch_valid_zero(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
            (0, 60, 480, 480, 80),
        ])

        self.assertIn(
            "mean 0.00 st, maximum 0 st",
            doc.brief_text,
        )

        self.assertIn(
            "100.0% repeated",
            doc.brief_text,
        )

    def test_B14_zero_duration_diagnostic(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
            (0, 84, 240, 0, 80),
            (0, 62, 480, 480, 80),
        ])

        brief = doc.brief_text

        self.assertIn(
            "MIDI EXTRACTION DIAGNOSTICS",
            brief,
        )

        self.assertIn(
            "zero_duration_note:", brief
        )

        self.assertIn(
            "Zero-duration notes excluded "
            "from melodic measurement: 1",
            brief,
        )

    def test_B15_bounded_diagnostics(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
        ])

        doc.errors.extend([
            f"test_diagnostic: number={i:03d}"
            for i in range(25)
        ])

        brief = to_brief(doc)

        self.assertIn(
            "25 recorded observation(s)",
            brief,
        )

        self.assertIn(
            "15 additional diagnostic(s)",
            brief,
        )

        self.assertIn(
            "test_diagnostic: number=009",
            brief,
        )

        self.assertNotIn(
            "test_diagnostic: number=010",
            brief,
        )

    def test_B16_missing_measurements(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
            (0, 62, 480, 480, 80),
        ])

        doc.activity = None

        for summary in doc.channels.values():
            summary.activity = None
            summary.melodic = None

        brief = to_brief(doc)

        self.assertIn(
            "Symbolic activity not measured",
            brief,
        )

        self.assertIn(
            "Melodic movement not measured",
            brief,
        )

        self.assertNotIn(
            "Melodic intervals:", brief
        )

    def test_B17_empty_document(self):
        doc = self.load([])

        brief = doc.brief_text

        self.assertIn(
            "0 active MIDI channel(s)", brief
        )

        self.assertIn(
            "Peak simultaneous notes: 0",
            brief,
        )

        self.assertNotIn("MIDI VELOCITY", brief)
        self.assertNotIn(
            "Polyphonic activity: 0.0%",
            brief,
        )

    def test_B18_deterministic_rendering(self):
        doc = self.load([
            (0, 60, 0, 480, 80),
            (0, 62, 480, 480, 90),
            (1, 64, 0, 960, 70),
            (9, 36, 0, 120, 100),
        ])

        self.assertEqual(
            to_brief(doc), doc.brief_text
        )

        self.assertEqual(
            to_brief(doc), to_brief(doc)
        )


if __name__ == "__main__":
    unittest.main()
