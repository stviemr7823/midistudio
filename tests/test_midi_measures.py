"""Exercise measure mapping through actual MIDI admission."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import mido

from midi_studio.engine.midi_reader import analyze_midi


TPB = 480


class MidiMeasureTests(unittest.TestCase):

    def setUp(self):
        self.tmp = TemporaryDirectory(
            prefix="midistudio-measures-"
        )
        self.addCleanup(self.tmp.cleanup)

    def load_segments(
        self,
        segments,
        explicit_meter=True,
        chunk_bars=16,
    ):
        midi = mido.MidiFile(
            type=0,
            ticks_per_beat=TPB,
        )
        track = mido.MidiTrack()
        midi.tracks.append(track)

        track.append(mido.MetaMessage(
            "set_tempo",
            tempo=500000,
            time=0,
        ))

        for numerator, denominator, bars in segments:
            if explicit_meter:
                track.append(mido.MetaMessage(
                    "time_signature",
                    numerator=numerator,
                    denominator=denominator,
                    time=0,
                ))

            remaining = int(
                TPB * 4 * numerator / denominator * bars
            )

            while remaining > 0:
                duration = min(TPB, remaining)

                track.append(mido.Message(
                    "note_on",
                    note=60,
                    velocity=80,
                    time=0,
                ))
                track.append(mido.Message(
                    "note_off",
                    note=60,
                    velocity=0,
                    time=duration,
                ))
                remaining -= duration

        path = Path(self.tmp.name) / "witness.mid"
        midi.save(path)

        return analyze_midi(
            path,
            chunk_bars=chunk_bars,
        )

    def assert_document(self, doc, starts, note_bars):
        self.assertIsNotNone(doc.measure_map)
        self.assertEqual(doc.duration_bars, len(starts))
        self.assertEqual(doc.measure_map.bar_starts, starts)

        actual = sorted({
            int(note["bar"])
            for note in doc.notes
        })

        self.assertEqual(actual, note_bars)

        for note in doc.notes:
            index = int(note["bar"])
            tick = int(note["start_tick"])
            measure = doc.measure_map.measures[index]

            self.assertGreaterEqual(
                tick, measure.start_tick
            )
            self.assertLess(
                tick, measure.end_tick
            )
            self.assertLess(
                index, doc.duration_bars
            )

    def test_W01_four_four(self):
        doc = self.load_segments([(4, 4, 4)])
        self.assert_document(
            doc,
            (0, 1920, 3840, 5760),
            [0, 1, 2, 3],
        )

    def test_W02_three_four(self):
        doc = self.load_segments([(3, 4, 4)])
        self.assert_document(
            doc,
            (0, 1440, 2880, 4320),
            [0, 1, 2, 3],
        )

    def test_W03_six_eight(self):
        doc = self.load_segments([(6, 8, 4)])
        self.assert_document(
            doc,
            (0, 1440, 2880, 4320),
            [0, 1, 2, 3],
        )

    def test_W04_two_two(self):
        doc = self.load_segments([(2, 2, 4)])
        self.assert_document(
            doc,
            (0, 1920, 3840, 5760),
            [0, 1, 2, 3],
        )

    def test_W05_mixed_meter(self):
        doc = self.load_segments([
            (4, 4, 2),
            (3, 4, 2),
        ])
        self.assert_document(
            doc,
            (0, 1920, 3840, 5280),
            [0, 1, 2, 3],
        )

    def test_W06_partial_final(self):
        doc = self.load_segments([(4, 4, 2.5)])
        self.assert_document(
            doc,
            (0, 1920, 3840),
            [0, 1, 2],
        )
        self.assertTrue(
            doc.measure_map.measures[-1].partial
        )

    def test_W07_default_meter(self):
        doc = self.load_segments(
            [(4, 4, 4)],
            explicit_meter=False,
        )
        self.assert_document(
            doc,
            (0, 1920, 3840, 5760),
            [0, 1, 2, 3],
        )

    def test_W08_section_bounds(self):
        doc = self.load_segments([(4, 4, 18.5)])

        self.assertEqual(doc.duration_bars, 19)
        self.assertEqual(
            [section.bars for section in doc.sections],
            ["1-16", "17-19"],
        )
        self.assertEqual(
            sum(s.total_notes for s in doc.sections),
            doc.total_notes,
        )

    def test_W09_silent_measures(self):
        midi = mido.MidiFile(
            type=0,
            ticks_per_beat=TPB,
        )
        track = mido.MidiTrack()
        midi.tracks.append(track)

        track.append(mido.Message(
            "note_on",
            note=60,
            velocity=80,
            time=4320,
        ))
        track.append(mido.Message(
            "note_off",
            note=60,
            time=480,
        ))
        track.append(mido.MetaMessage(
            "end_of_track",
            time=2880,
        ))

        path = Path(self.tmp.name) / "rests.mid"
        midi.save(path)

        doc = analyze_midi(path)

        self.assert_document(
            doc,
            (0, 1920, 3840, 5760),
            [2],
        )

        self.assertEqual(doc.sections[0].bars, "1-4")
        self.assertEqual(doc.total_notes, 1)
        self.assertEqual(doc.note_density, 0.25)

    def test_W10_tempo_preservation(self):
        doc = self.load_segments([(6, 8, 4)])

        self.assertAlmostEqual(
            doc.duration_seconds, 6.0
        )
        self.assertAlmostEqual(
            float(doc.notes[0]["duration_sec"]),
            0.5,
        )

    def test_W11_interrupted_measure(self):
        doc = self.load_segments([
            (4, 4, 0.5),
            (3, 4, 2),
        ])

        self.assert_document(
            doc,
            (0, 960, 2400),
            [0, 1, 2],
        )
        self.assertTrue(
            doc.measure_map.measures[0].partial
        )

    def test_W12_cross_track_meter_order(self):
        midi = mido.MidiFile(
            type=1,
            ticks_per_beat=TPB,
        )

        late_track = mido.MidiTrack()
        early_track = mido.MidiTrack()
        notes = mido.MidiTrack()

        midi.tracks.extend([
            late_track,
            early_track,
            notes,
        ])

        late_track.append(mido.MetaMessage(
            "time_signature",
            numerator=3,
            denominator=4,
            time=3840,
        ))

        early_track.append(mido.MetaMessage(
            "time_signature",
            numerator=4,
            denominator=4,
            time=0,
        ))

        for _ in range(14):
            notes.append(mido.Message(
                "note_on",
                note=60,
                velocity=80,
                time=0,
            ))
            notes.append(mido.Message(
                "note_off",
                note=60,
                time=480,
            ))

        path = Path(self.tmp.name) / "mixed.mid"
        midi.save(path)

        doc = analyze_midi(path)

        self.assert_document(
            doc,
            (0, 1920, 3840, 5280),
            [0, 1, 2, 3],
        )

        self.assertEqual(
            [s.signature for s in doc.time_signatures],
            ["4/4", "3/4"],
        )


if __name__ == "__main__":
    unittest.main()
