from fractions import Fraction
import unittest

import mido

from midi_studio.midi.inspection import inspect_midi

from midi_studio.midi.inspection.chronology import (
    build_chronology,
)


class MidiChronologyTests(unittest.TestCase):

    def build(self, messages, midi_format=0):
        mid = mido.MidiFile(
            type=midi_format,
            ticks_per_beat=480,
        )
        track = mid.add_track()
        track.extend(messages)

        return build_chronology(inspect_midi(mid))

    def test_default_timing(self):
        chronology = self.build([
            mido.MetaMessage(
                "end_of_track", time=1920
            )
        ])

        p = chronology.position_at(480)

        self.assertEqual(p.measure, 1)
        self.assertEqual(p.beat, 2)
        self.assertEqual(p.beat_fraction, 0)
        self.assertEqual(p.elapsed_seconds, 0.5)
        self.assertEqual(p.bpm, 120)
        self.assertTrue(p.tempo_is_default)
        self.assertTrue(p.meter_is_default)

    def test_tempo_integration(self):
        chronology = self.build([
            mido.MetaMessage(
                "set_tempo", tempo=500000
            ),
            mido.MetaMessage(
                "set_tempo",
                tempo=1000000, time=480
            ),
            mido.MetaMessage(
                "end_of_track", time=1440
            ),
        ])

        p = chronology.position_at(960)

        self.assertAlmostEqual(
            p.elapsed_seconds, 1.5
        )
        self.assertEqual(p.bpm, 60)
        self.assertEqual(p.tempo_identity, (0, 1))

    def test_fractional_beat(self):
        chronology = self.build([
            mido.MetaMessage(
                "end_of_track", time=1920
            )
        ])

        p = chronology.position_at(600)

        self.assertEqual(p.beat, 2)
        self.assertEqual(
            p.beat_fraction, Fraction(1, 4)
        )

    def test_measure_boundary(self):
        chronology = self.build([
            mido.MetaMessage(
                "end_of_track", time=3840
            )
        ])

        p = chronology.position_at(1920)

        self.assertEqual(p.measure, 2)
        self.assertEqual(p.beat, 1)
        self.assertEqual(p.beat_fraction, 0)

    def test_meter_change(self):
        chronology = self.build([
            mido.MetaMessage(
                "time_signature",
                numerator=4, denominator=4
            ),
            mido.MetaMessage(
                "time_signature",
                numerator=6, denominator=8,
                time=1920,
            ),
            mido.MetaMessage(
                "end_of_track", time=1440
            ),
        ])

        p = chronology.position_at(2280)

        self.assertEqual(p.measure, 2)
        self.assertEqual(p.beat, 2)
        self.assertEqual(
            p.beat_fraction, Fraction(1, 2)
        )
        self.assertEqual(
            (p.numerator, p.denominator), (6, 8)
        )
        self.assertEqual(p.meter_identity, (0, 1))

    def test_delayed_declarations(self):
        chronology = self.build([
            mido.MetaMessage(
                "set_tempo",
                tempo=750000, time=480
            ),
            mido.MetaMessage(
                "time_signature",
                numerator=3, denominator=4
            ),
            mido.MetaMessage(
                "end_of_track", time=1440
            ),
        ])

        before = chronology.position_at(0)
        after = chronology.position_at(480)

        self.assertTrue(before.tempo_is_default)
        self.assertTrue(before.meter_is_default)
        self.assertFalse(after.tempo_is_default)
        self.assertFalse(after.meter_is_default)

    def test_ordered_same_track_override(self):
        chronology = self.build([
            mido.MetaMessage(
                "set_tempo", tempo=500000
            ),
            mido.MetaMessage(
                "set_tempo", tempo=750000
            ),
            mido.MetaMessage(
                "end_of_track", time=480
            ),
        ])

        self.assertEqual(chronology.conflicts, ())
        self.assertEqual(
            chronology.position_at(0).tempo_us,
            750000,
        )
        self.assertEqual(len(chronology.events), 3)

    def test_repeated_declaration(self):
        chronology = self.build([
            mido.MetaMessage(
                "set_tempo", tempo=500000
            ),
            mido.MetaMessage(
                "set_tempo", tempo=500000,
                time=480
            ),
            mido.MetaMessage(
                "end_of_track", time=480
            ),
        ])

        self.assertEqual(chronology.conflicts, ())
        self.assertEqual(
            chronology.position_at(480).tempo_identity,
            (0, 1),
        )

    def test_interval_queries(self):
        chronology = self.build([
            mido.Message(
                "program_change", program=40
            ),
            mido.Message(
                "program_change", program=41,
                time=480
            ),
            mido.Message(
                "program_change", program=42
            ),
            mido.MetaMessage(
                "end_of_track", time=480
            ),
        ])

        found = chronology.positioned_events(
            480, 480
        )

        self.assertEqual(len(found), 2)
        self.assertEqual(
            found[0].event.value("program"), 41
        )
        self.assertEqual(
            found[1].event.value("program"), 42
        )
        self.assertEqual(found[0].position.beat, 2)

    def test_terminal_position(self):
        chronology = self.build([
            mido.MetaMessage(
                "end_of_track", time=1920
            )
        ])

        p = chronology.position_at(1920)

        self.assertEqual(p.measure, 1)
        self.assertEqual(p.beat, 4)
        self.assertEqual(p.beat_fraction, 1)

    def test_unsupported_format_two(self):
        mid = mido.MidiFile(type=2)
        mid.add_track()

        with self.assertRaises(ValueError):
            build_chronology(inspect_midi(mid))

    def test_unsupported_smpte(self):
        mid = mido.MidiFile(
            type=0, ticks_per_beat=-6360
        )
        mid.add_track()

        with self.assertRaises(ValueError):
            build_chronology(inspect_midi(mid))

    def test_invalid_position(self):
        chronology = self.build([
            mido.MetaMessage(
                "end_of_track", time=480
            )
        ])

        for tick in (-1, 481):
            with self.assertRaises(ValueError):
                chronology.position_at(tick)


    def test_terminal_meter_attribution(self):
        chronology = self.build([
            mido.MetaMessage(
                "time_signature",
                numerator=4, denominator=4,
            ),
            mido.MetaMessage(
                "time_signature",
                numerator=3, denominator=4,
                time=1920,
            ),
            mido.MetaMessage("end_of_track"),
        ])

        p = chronology.position_at(1920)

        self.assertEqual(p.measure, 1)
        self.assertEqual(p.beat, 4)
        self.assertEqual(p.beat_fraction, 1)
        self.assertEqual(
            (p.numerator, p.denominator), (4, 4)
        )
        self.assertEqual(p.meter_identity, (0, 0))

        declaration = chronology.meter_declarations[-1]

        self.assertEqual(declaration.tick, 1920)
        self.assertEqual(declaration.numerator, 3)
        self.assertEqual(declaration.identity, (0, 1))

    def test_terminal_meter_with_default(self):
        chronology = self.build([
            mido.MetaMessage(
                "time_signature",
                numerator=6, denominator=8,
                time=1920,
            ),
            mido.MetaMessage("end_of_track"),
        ])

        p = chronology.position_at(1920)

        self.assertTrue(p.meter_is_default)
        self.assertEqual(
            (p.numerator, p.denominator), (4, 4)
        )

    def test_zero_length_explicit_meter(self):
        chronology = self.build([
            mido.MetaMessage(
                "time_signature",
                numerator=3, denominator=4,
            ),
            mido.MetaMessage("end_of_track"),
        ])

        p = chronology.position_at(0)

        self.assertEqual(
            (p.numerator, p.denominator), (3, 4)
        )
        self.assertEqual(p.meter_identity, (0, 0))
        self.assertEqual(p.beat_fraction, 0)

    def test_terminal_repeated_meter(self):
        chronology = self.build([
            mido.MetaMessage(
                "time_signature",
                numerator=4, denominator=4,
            ),
            mido.MetaMessage(
                "time_signature",
                numerator=4, denominator=4,
                time=960,
            ),
            mido.MetaMessage(
                "time_signature",
                numerator=4, denominator=4,
                time=960,
            ),
        ])

        p = chronology.position_at(1920)

        self.assertEqual(p.meter_identity, (0, 1))
        self.assertEqual(p.beat_fraction, 1)
        self.assertEqual(chronology.conflicts, ())

    def test_cross_track_tempo_conflict(self):
        mid = mido.MidiFile(
            type=1, ticks_per_beat=480
        )

        first = mid.add_track()
        first.append(
            mido.MetaMessage(
                "set_tempo", tempo=500000
            )
        )

        second = mid.add_track()
        second.append(
            mido.MetaMessage(
                "set_tempo", tempo=750000
            )
        )

        chronology = build_chronology(
            inspect_midi(mid)
        )

        self.assertEqual(len(chronology.conflicts), 1)

        conflict = chronology.conflicts[0]

        self.assertEqual(conflict.tick, 0)
        self.assertEqual(
            conflict.identities, ((0, 0), (1, 0))
        )
        self.assertEqual(
            chronology.position_at(0).tempo_us,
            750000,
        )

    def test_cross_track_final_agreement(self):
        mid = mido.MidiFile(
            type=1, ticks_per_beat=480
        )

        first = mid.add_track()

        first.extend([
            mido.MetaMessage(
                "set_tempo", tempo=500000
            ),
            mido.MetaMessage(
                "set_tempo", tempo=750000
            ),
        ])

        second = mid.add_track()
        second.append(
            mido.MetaMessage(
                "set_tempo", tempo=750000
            )
        )

        chronology = build_chronology(
            inspect_midi(mid)
        )

        self.assertEqual(chronology.conflicts, ())
        self.assertEqual(len(chronology.events), 3)

    def test_cross_track_meter_conflict(self):
        mid = mido.MidiFile(
            type=1, ticks_per_beat=480
        )

        for numerator in (3, 4):
            track = mid.add_track()
            track.extend([
                mido.MetaMessage(
                    "time_signature",
                    numerator=numerator,
                    denominator=4,
                ),
                mido.MetaMessage(
                    "end_of_track", time=1920
                ),
            ])

        chronology = build_chronology(
            inspect_midi(mid)
        )

        self.assertEqual(len(chronology.conflicts), 1)
        self.assertEqual(
            chronology.conflicts[0].message_type,
            "time_signature",
        )
        self.assertEqual(
            chronology.position_at(0).numerator, 4
        )


if __name__ == "__main__":
    unittest.main()
