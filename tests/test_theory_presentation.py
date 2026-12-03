import copy
import unittest

from midi_studio.engine.theory_report import (
    boundary_regions,
    summarize_tempo,
)


def measures(count=8, width=400):
    return [
        {
            "start_tick": i * width,
            "end_tick": (i + 1) * width,
        }
        for i in range(count)
    ]


def tempo(*pairs):
    return [
        {"tick": t, "bpm": bpm}
        for t, bpm in pairs
    ]


class TheoryPresentationTests(unittest.TestCase):

    def test_boundary_consolidation(self):
        rows = [
            {"bar_1": 10, "families": ["harmony"]},
            {"bar_1": 11, "families": ["rhythm"]},
            {"bar_1": 13, "families": ["texture"]},
        ]

        original = copy.deepcopy(rows)
        regions = boundary_regions(rows)

        self.assertEqual(
            [(r["start"], r["end"]) for r in regions],
            [(10, 11), (13, 13)],
        )

        self.assertEqual(
            regions[0]["families"],
            ["harmony", "rhythm"],
        )

        self.assertEqual(rows, original)

    def test_empty_boundaries(self):
        self.assertEqual(boundary_regions([]), [])

    def test_constant_tempo(self):
        result = summarize_tempo(
            tempo((0, 120)), measures(), 100
        )

        self.assertEqual(result["prevailing"], 120)
        self.assertEqual(result["departure_count"], 0)

    def test_weighted_median(self):
        result = summarize_tempo(
            tempo(
                (0, 120),
                (2800, 80),
                (2900, 90),
                (3000, 100),
            ),
            measures(), 100,
        )

        self.assertEqual(result["prevailing"], 120)
        self.assertEqual(result["minimum"], 80)
        self.assertEqual(result["maximum"], 120)

    def test_sustained_departure_and_barline(self):
        result = summarize_tempo(
            tempo(
                (0, 120),
                (400, 80),
                (800, 120),
            ),
            measures(), 100,
        )

        self.assertEqual(result["departure_count"], 1)

        row = result["departures"][0]

        self.assertEqual(row["start_measure"], 2)
        self.assertEqual(row["end_measure"], 2)
        self.assertEqual(row["duration_quarters"], 4)

    def test_contiguous_varying_departures(self):
        result = summarize_tempo(
            tempo(
                (0, 120),
                (400, 80),
                (600, 90),
                (800, 120),
            ),
            measures(), 100,
        )

        self.assertEqual(result["departure_count"], 1)
        self.assertEqual(
            result["departures"][0]["minimum"], 80
        )
        self.assertEqual(
            result["departures"][0]["maximum"], 90
        )

    def test_short_departure_not_reported(self):
        result = summarize_tempo(
            tempo(
                (0, 120),
                (400, 80),
                (700, 120),
            ),
            measures(), 100,
        )

        self.assertEqual(result["departure_count"], 0)

    def test_separated_departures_not_merged(self):
        result = summarize_tempo(
            tempo(
                (0, 120),
                (400, 80),
                (600, 120),
                (800, 80),
                (1000, 120),
            ),
            measures(), 100,
        )

        self.assertEqual(result["departure_count"], 0)

    def test_duplicate_tempo_tick(self):
        result = summarize_tempo(
            tempo((0, 80), (0, 120)),
            measures(), 100,
        )

        self.assertEqual(result["prevailing"], 120)
        self.assertEqual(result["distinct_tempos"], 1)

    def test_end_indication_without_duration(self):
        result = summarize_tempo(
            tempo((0, 120), (3200, 60)),
            measures(), 100,
        )

        self.assertEqual(result["minimum"], 120)

    def test_uncovered_tempo(self):
        self.assertIsNone(
            summarize_tempo(
                tempo((100, 120)), measures(), 100
            )
        )

    def test_example_budget(self):
        pairs = [(0, 120)]

        for i in range(8):
            start = 400 + 800 * i
            pairs.extend([
                (start, 80),
                (start + 400, 120),
            ])

        result = summarize_tempo(
            tempo(*pairs), measures(24), 100
        )

        self.assertEqual(result["departure_count"], 8)
        self.assertEqual(len(result["departures"]), 6)


if __name__ == "__main__":
    unittest.main()
