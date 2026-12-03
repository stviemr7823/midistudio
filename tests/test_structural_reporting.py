import unittest

from fractions import Fraction

from midi_studio.engine.structural_reporting import (
    measure_interval,
    select_regions,
    compact_relationships,
)


def rows(count=40):
    return [
        {
            "measure": {
                "bar_1": i+1,
                "start_tick": str(i*400),
                "end_tick": str((i+1)*400),
                "numerator": 4,
                "denominator": 4,
            }
        }
        for i in range(count)
    ]


def region(a, b, c, shift=0, mode="exact"):
    return {
        "source_start": str(a),
        "source_end": str(b),
        "target_start": str(c),
        "target_end": str(c+b-a),
        "duration_ticks": str(b-a),
        "source_bar": 1,
        "target_bar": 1,
        "mode": mode,
        "index": 0,
        "shift": shift,
    }


class StructuralReportingTests(unittest.TestCase):

    def test_duration_selection(self):
        result = select_regions([
            region(0, 700, 1600),
            region(0, 800, 1600),
        ], 100)

        self.assertEqual(result["rejected_short"], 1)
        self.assertEqual(len(result["selected"]), 1)

    def test_overlapping_passages(self):
        result = select_regions([
            region(0, 1600, 800),
        ], 100)

        self.assertEqual(result["rejected_overlap"], 1)
        self.assertEqual(result["selected"], [])

    def test_touching_passages_allowed(self):
        result = select_regions([
            region(0, 800, 800),
        ], 100)

        self.assertEqual(len(result["selected"]), 1)

    def test_exact_relative_duplicate(self):
        result = select_regions([
            region(0, 1600, 4000),
            region(0, 1600, 4000, mode="relative"),
        ], 100)

        self.assertEqual(result["duplicate_intervals"], 1)

    def test_different_shift_retained(self):
        result = select_regions([
            region(0, 1600, 4000, shift=0),
            region(0, 1600, 4000, shift=5),
        ], 100)

        self.assertEqual(len(result["selected"]), 2)

    def test_nested_variant_suppressed(self):
        result = select_regions([
            region(0, 1600, 4000),
            region(100, 1500, 4100),
        ], 100)

        self.assertEqual(len(result["selected"]), 1)

    def test_fractional_chronology(self):
        self.assertEqual(
            measure_interval(rows(), Fraction(1, 2), 800),
            (1, 2),
        )

    def test_final_measure(self):
        self.assertEqual(
            measure_interval(rows(), 15600, 16000),
            (40, 40),
        )

    def test_limit(self):
        result = select_regions([
            region(0, 800, 2000+i*1000)
            for i in range(8)
        ], 100, limit=2)

        self.assertEqual(len(result["selected"]), 2)
        self.assertEqual(result["eligible"], 8)

    def test_empty(self):
        result = compact_relationships(
            rows(), {}, [], 100
        )

        self.assertEqual(result["relationships"], [])

    def test_exact_passage_bounds(self):
        result = compact_relationships(
            rows(), {},
            [region(0, 1600, 4000)],
            100,
        )

        item = result["relationships"][0]

        self.assertEqual(item["source_start_measure"], 1)
        self.assertEqual(item["source_end_measure"], 4)
        self.assertEqual(item["target_start_measure"], 11)
        self.assertEqual(item["target_end_measure"], 14)
        self.assertEqual(item["duration_quarters"], "16")
        self.assertEqual(item["displacement_ticks"], "4000")

    def test_zero_limit(self):
        result = select_regions([
            region(0, 800, 1600)
        ], 100, limit=0)

        self.assertEqual(result["selected"], [])


if __name__ == "__main__":
    unittest.main()
