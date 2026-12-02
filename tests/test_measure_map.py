"""Regression witnesses for deterministic musical time."""

import unittest
from fractions import Fraction

from midi_studio.engine.measure_map import build_measure_map


class MeasureMapTests(unittest.TestCase):

    def test_W01_four_four(self):
        m = build_measure_map(480, 7680, [(0, 4, 4)])
        self.assertEqual(m.bar_count, 4)
        self.assertEqual(m.bar_starts, (0, 1920, 3840, 5760))

    def test_W02_three_four(self):
        m = build_measure_map(480, 5760, [(0, 3, 4)])
        self.assertEqual(m.bar_count, 4)
        self.assertEqual(m.bar_starts, (0, 1440, 2880, 4320))

    def test_W03_six_eight(self):
        m = build_measure_map(480, 5760, [(0, 6, 8)])
        self.assertEqual(m.bar_count, 4)
        self.assertEqual(m.bar_starts, (0, 1440, 2880, 4320))
        self.assertEqual(m.tick_to_bar_beat(240), (1, 2))
        self.assertEqual(m.tick_to_bar_beat(1200), (1, 6))

    def test_W04_two_two(self):
        m = build_measure_map(480, 7680, [(0, 2, 2)])
        self.assertEqual(m.bar_count, 4)
        self.assertEqual(m.bar_starts, (0, 1920, 3840, 5760))
        self.assertEqual(m.tick_to_bar_beat(960), (1, 2))

    def test_W05_mixed_meter(self):
        m = build_measure_map(
            480, 6720,
            [(0, 4, 4), (3840, 3, 4)],
        )
        self.assertEqual(m.bar_count, 4)
        self.assertEqual(m.bar_starts, (0, 1920, 3840, 5280))
        self.assertEqual(m.tick_to_bar_beat(3840), (3, 1))
        self.assertEqual(m.tick_to_bar_beat(5760), (4, 2))

    def test_W06_partial_final_bar(self):
        m = build_measure_map(480, 4800)
        self.assertEqual(m.bar_count, 3)
        self.assertEqual(m.bar_starts, (0, 1920, 3840))
        self.assertTrue(m.measures[-1].partial)
        self.assertEqual(m.measures[-1].length_ticks, 960)

    def test_W07_default_meter(self):
        m = build_measure_map(480, 7680)
        self.assertEqual(m.bar_count, 4)
        self.assertEqual(m.measures[0].numerator, 4)
        self.assertEqual(m.measures[0].denominator, 4)

    def test_W08_exact_boundary(self):
        m = build_measure_map(480, 3840)
        self.assertEqual(m.tick_to_bar(1919), 0)
        self.assertEqual(m.tick_to_bar(1920), 1)
        self.assertEqual(m.tick_to_bar_beat(1920), (2, 1))

    def test_W09_exact_endpoint(self):
        m = build_measure_map(480, 3840)
        self.assertEqual(m.bar_count, 2)
        self.assertEqual(m.tick_to_bar(3840), 1)
        self.assertEqual(m.tick_to_bar_beat(3840), (2, 4))

    def test_W10_interrupted_measure(self):
        m = build_measure_map(
            480, 3840,
            [(0, 4, 4), (960, 3, 4)],
        )
        self.assertEqual(m.bar_count, 3)
        self.assertEqual(m.bar_starts, (0, 960, 2400))
        self.assertTrue(m.measures[0].partial)
        self.assertEqual(m.tick_to_bar_beat(960), (2, 1))

    def test_W11_delayed_meter(self):
        m = build_measure_map(480, 3360, [(1920, 3, 4)])
        self.assertEqual(m.bar_count, 2)
        self.assertEqual(m.measures[0].numerator, 4)
        self.assertEqual(m.measures[1].numerator, 3)

    def test_W12_repeated_meter(self):
        m = build_measure_map(
            480, 3840,
            [(0, 4, 4), (960, 4, 4)],
        )
        self.assertEqual(m.bar_count, 2)
        self.assertEqual(m.bar_starts, (0, 1920))
        self.assertFalse(m.measures[0].partial)

    def test_W13_same_tick_declarations(self):
        m = build_measure_map(
            480, 2880,
            [(0, 4, 4), (0, 3, 4)],
        )
        self.assertEqual(m.bar_count, 2)
        self.assertEqual(m.measures[0].numerator, 3)

    def test_W14_unsorted_declarations(self):
        m = build_measure_map(
            480, 3360,
            [(1920, 3, 4), (0, 4, 4)],
        )
        self.assertEqual(m.bar_starts, (0, 1920))

    def test_W15_fractional_boundaries(self):
        m = build_measure_map(101, 303, [(0, 3, 8)])
        self.assertEqual(m.bar_count, 2)
        self.assertEqual(m.bar_start_tick(1), Fraction(303, 2))
        self.assertEqual(m.tick_to_bar(151), 0)
        self.assertEqual(m.tick_to_bar(152), 1)

    def test_W16_empty_score(self):
        m = build_measure_map(480, 0)
        self.assertEqual(m.bar_count, 1)
        self.assertEqual(m.tick_to_bar_beat(0), (1, 1))
        self.assertTrue(m.measures[0].partial)

    def test_W17_silent_measures(self):
        m = build_measure_map(480, 7680)
        self.assertEqual(m.bar_count, 4)
        self.assertEqual(m.tick_to_bar_beat(4080), (3, 1))

    def test_W18_outside_score(self):
        m = build_measure_map(480, 3840)
        self.assertEqual(m.tick_to_bar_beat(-100), (1, 1))
        self.assertEqual(m.tick_to_bar_beat(9000), (2, 4))

    def test_W19_terminal_meter_change(self):
        m = build_measure_map(
            480, 1920,
            [(0, 4, 4), (1920, 3, 4)],
        )
        self.assertEqual(m.bar_count, 1)
        self.assertEqual(m.measures[0].numerator, 4)

    def test_W20_invalid_input(self):
        for args in [
            (0, 1920, []),
            (480, -1, []),
            (480, 1920, [(0, 0, 4)]),
            (480, 1920, [(0, 4, 3)]),
            (480, 1920, [(-1, 4, 4)]),
        ]:
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    build_measure_map(*args)

    def test_W21_measure_continuity(self):
        m = build_measure_map(
            480, 12000,
            [(0, 6, 8), (5000, 3, 4), (9000, 2, 2)],
        )

        self.assertEqual(m.measures[0].start_tick, 0)
        self.assertEqual(m.measures[-1].end_tick, 12000)

        for i, measure in enumerate(m.measures):
            self.assertEqual(measure.index, i)
            self.assertGreater(measure.length_ticks, 0)

            if i > 0:
                self.assertEqual(
                    m.measures[i - 1].end_tick,
                    measure.start_tick,
                )


if __name__ == "__main__":
    unittest.main()
