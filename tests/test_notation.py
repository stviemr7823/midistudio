import unittest

from fractions import Fraction as F

from midi_studio.score.notation import (
    NotatedPitch as P,
    NotatedEvent as E,
    NotatedMeasure as M,
    staff_position,
    ledger_positions,
    accidental_marks, measure_layout, NotationExcerpt, NotatedStaff,
)


class NotationTests(unittest.TestCase):

    def test_midi_pitch(self):
        self.assertEqual(P("C", 4).midi_pitch, 60)
        self.assertEqual(P("F", 4, 1).midi_pitch, 66)
        self.assertEqual(P("B", 4, -1).midi_pitch, 70)

    def test_treble_positions(self):
        self.assertEqual(staff_position(P("E", 4), "treble"), 0)
        self.assertEqual(staff_position(P("C", 4), "treble"), -2)
        self.assertEqual(staff_position(P("F", 5), "treble"), 8)

    def test_bass_positions(self):
        self.assertEqual(staff_position(P("G", 2), "bass"), 0)
        self.assertEqual(staff_position(P("A", 3), "bass"), 8)
        self.assertEqual(staff_position(P("C", 4), "bass"), 10)

    def test_alto_positions(self):
        self.assertEqual(staff_position(P("F", 3), "alto"), 0)
        self.assertEqual(staff_position(P("C", 4), "alto"), 4)

    def test_ledger_lines(self):
        self.assertEqual(ledger_positions(-5), (-2, -4))
        self.assertEqual(ledger_positions(-1), ())
        self.assertEqual(ledger_positions(8), ())
        self.assertEqual(ledger_positions(13), (10, 12))

    def test_accidental_does_not_move_notehead(self):
        self.assertEqual(
            staff_position(P("F", 4), "treble"),
            staff_position(P("F", 4, 1), "treble"),
        )

    def test_rest(self):
        self.assertTrue(E(F(0), F(1)).is_rest)

    def test_chord(self):
        e = E(F(0), F(4), (
            P("C", 4), P("E", 4), P("G", 4)
        ))
        self.assertFalse(e.is_rest)
        self.assertEqual(len(e.pitches), 3)

    def test_measure_capacity(self):
        m = M(1, (), (6, 8))
        self.assertEqual(m.capacity, F(3))

    def test_measure_overflow(self):
        with self.assertRaises(ValueError):
            M(1, (E(F(3), F(2)),))

    def test_overlapping_events(self):
        with self.assertRaises(ValueError):
            M(1, (
                E(F(0), F(2)),
                E(F(1), F(1)),
            ))

    def test_accidental_carry(self):
        sharp = P("F", 4, 1)
        natural = P("F", 4)
        m = M(1, tuple(E(F(i), F(1), (p,)) for i,p in enumerate((sharp,sharp,natural,natural))))
        self.assertEqual(accidental_marks(m), ({sharp:1}, {}, {natural:0}, {}))

    def test_compact_layout(self):
        m = M(1, (E(F(0), F(4), (P("C", 4),)),))
        excerpt = NotationExcerpt((NotatedStaff("treble", (m,)),))
        self.assertLess(measure_layout(excerpt)[0][2], 260)

    def test_dense_layout(self):
        m = M(1, tuple(E(F(i,2), F(1,2), (P("C",4),)) for i in range(8)))
        excerpt = NotationExcerpt((NotatedStaff("treble", (m,)),))
        self.assertGreaterEqual(measure_layout(excerpt)[0][1] / 8, 42)

    def test_dotted_duration(self):
        e = E(F(0), F(3,2))
        self.assertTrue(e.dotted)
        self.assertEqual(e.base_duration, F(1))

    def test_key_signature(self):
        sharp, natural = P("F",4,1), P("F",4)
        m = M(1, (E(F(0),F(1),(sharp,)), E(F(1),F(1),(natural,))), key_signature=1)
        self.assertEqual(accidental_marks(m), ({}, {natural:0}))

    def test_beams(self):
        from midi_studio.score.notation import beam_groups
        m = M(1, tuple(E(F(i,2),F(1,2),(P("G",4),)) for i in range(8)))
        self.assertEqual(beam_groups(m), ((0,1),(2,3),(4,5),(6,7)))

    def test_invalid_pitch(self):
        with self.assertRaises(ValueError):
            P("H", 4)

    def test_invalid_duration(self):
        with self.assertRaises(ValueError):
            E(F(0), F(0))


if __name__ == "__main__":
    unittest.main()
