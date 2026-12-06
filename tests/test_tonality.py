"""Exact tonal evidence and interpretation contracts."""

import subprocess
import sys
import unittest

from fractions import Fraction
from unittest.mock import patch

import numpy as np

from midi_studio.midi.models import NOTE_DTYPE
from midi_studio.midi.measure_map import build_measure_map

from midi_studio.score.vertical import reconstruct_verticals

from midi_studio.score.tonality import (
    TonalEvidence,
    TonalWeighting,
    TonalStatus,
    collect_evidence,
    interpret_evidence,
    analyze_global,
    analyze_interval,
    analyze_windows,
)


def make_notes(rows):

    notes = np.zeros(len(rows), dtype=NOTE_DTYPE)

    for i, (channel, pitch, start, duration) in enumerate(rows):

        notes[i]["channel"] = channel
        notes[i]["pitch"] = pitch
        notes[i]["start_tick"] = start
        notes[i]["duration_ticks"] = duration

    return notes


def fixture(rows, total=1920):

    notes = make_notes(rows)

    mapping = build_measure_map(480, total)

    verticals = reconstruct_verticals(notes, mapping)

    return notes, verticals, mapping


class TonalityTests(unittest.TestCase):

    def test_three_weighting_methods(self):

        notes, verticals, _ = fixture([
            (0, 60, 0, 480),
            (1, 72, 0, 480),
            (2, 64, 0, 480),
            (3, 67, 0, 480),
        ])

        expected = {
            TonalWeighting.FREQUENCY: (2, 1, 1),
            TonalWeighting.NOTE_DURATION: (960, 480, 480),
            TonalWeighting.VERTICAL_DURATION: (480, 480, 480),
        }

        for weighting, values in expected.items():

            evidence = collect_evidence(
                notes, verticals,
                start_tick=0,
                end_tick=480,
                weighting=weighting,
            )

            self.assertEqual(
                tuple(evidence.weights[p] for p in (0, 4, 7)),
                values,
            )

    def test_exact_interval_clipping(self):

        notes, verticals, _ = fixture([
            (0, 60, 0, 480),
            (1, 64, 240, 480),
        ])

        for weighting in (
            TonalWeighting.NOTE_DURATION,
            TonalWeighting.VERTICAL_DURATION,
        ):

            evidence = collect_evidence(
                notes, verticals,
                start_tick=120,
                end_tick=600,
                weighting=weighting,
            )

            self.assertEqual(evidence.weights[0], 360)
            self.assertEqual(evidence.weights[4], 360)

    def test_fractional_interval(self):

        notes, verticals, _ = fixture([
            (0, 60, 0, 480),
        ])

        evidence = collect_evidence(
            notes, verticals,
            start_tick=Fraction(1, 3),
            end_tick=Fraction(480),
        )

        self.assertEqual(
            evidence.weights[0],
            Fraction(1439, 3),
        )

    def test_frequency_onset_semantics(self):

        notes, verticals, _ = fixture([
            (0, 60, 0, 480),
            (1, 64, 240, 480),
            (2, 67, 480, 480),
        ])

        evidence = collect_evidence(
            notes, verticals,
            start_tick=240,
            end_tick=480,
            weighting=TonalWeighting.FREQUENCY,
        )

        self.assertEqual(evidence.total_weight, 1)
        self.assertEqual(evidence.weights[4], 1)

    def test_percussion_exclusion(self):

        notes, verticals, _ = fixture([
            (0, 60, 0, 480),
            (9, 38, 0, 480),
        ])

        for weighting in TonalWeighting:

            evidence = collect_evidence(
                notes, verticals,
                start_tick=0,
                end_tick=480,
                weighting=weighting,
            )

            self.assertEqual(evidence.weights[2], 0)

    def test_silent_interval(self):

        notes, verticals, _ = fixture([])

        with patch(
            "midi_studio.score.tonality._load_library"
        ) as load:

            result = analyze_interval(
                notes, verticals,
                start_tick=0,
                end_tick=480,
            )

            load.assert_not_called()

        self.assertEqual(
            result.status,
            TonalStatus.NO_PITCHED_EVIDENCE,
        )

    def test_uniform_evidence(self):

        evidence = TonalEvidence(
            Fraction(0), Fraction(480),
            TonalWeighting.VERTICAL_DURATION,
            tuple(Fraction(480) for _ in range(12)),
        )

        with patch(
            "midi_studio.score.tonality._load_library"
        ) as load:

            result = interpret_evidence(evidence)

            load.assert_not_called()

        self.assertEqual(
            result.status,
            TonalStatus.UNIFORM_EVIDENCE,
        )

    def test_controlled_major_profile(self):

        evidence = TonalEvidence(
            Fraction(0), Fraction(480),
            TonalWeighting.VERTICAL_DURATION,
            tuple(map(Fraction, [
                8, 0, 2, 0, 6, 4,
                0, 8, 0, 2, 0, 4,
            ])),
        )

        result = interpret_evidence(evidence)

        self.assertEqual(
            result.status, TonalStatus.INTERPRETED
        )

        self.assertEqual(result.leading.tonic_pc, 0)
        self.assertEqual(result.leading.mode, "major")
        self.assertEqual(len(result.candidates), 24)
        self.assertGreaterEqual(result.margin, 0)

    def test_controlled_minor_profile(self):

        weights = [0] * 12

        for pc, weight in (
            (9, 8), (11, 2), (0, 6),
            (2, 4), (4, 8), (5, 2), (8, 4),
        ):
            weights[pc] = weight

        evidence = TonalEvidence(
            Fraction(0), Fraction(480),
            TonalWeighting.VERTICAL_DURATION,
            tuple(map(Fraction, weights)),
        )

        result = interpret_evidence(evidence)

        self.assertEqual(
            result.status, TonalStatus.INTERPRETED
        )

        self.assertEqual(result.leading.tonic_pc, 9)
        self.assertEqual(result.leading.mode, "minor")

    def test_missing_library(self):

        notes, verticals, mapping = fixture([
            (0, 60, 0, 480),
        ])

        with patch(
            "midi_studio.score.tonality._load_library",
            side_effect=ImportError("fixture"),
        ):

            result = analyze_global(
                notes, verticals, mapping
            )

        self.assertEqual(
            result.status,
            TonalStatus.LIBRARY_UNAVAILABLE,
        )

    def test_global_and_interval_parity(self):

        notes, verticals, mapping = fixture([
            (0, 60, 0, 480),
            (1, 64, 0, 480),
            (2, 67, 0, 480),
        ])

        global_result = analyze_global(
            notes, verticals, mapping
        )

        interval_result = analyze_interval(
            notes, verticals,
            start_tick=0,
            end_tick=mapping.total_ticks,
        )

        self.assertEqual(global_result, interval_result)

    def test_window_prefix_parity(self):

        notes, verticals, mapping = fixture([
            (0, 60, 0, 3840),
            (1, 64, 960, 3840),
            (2, 67, 2880, 2880),
            (3, 69, 3840, 1920),
        ], 7680)

        # Isolate evidence construction from the library.

        with patch(
            "midi_studio.score.tonality.interpret_evidence",
            side_effect=lambda e: e,
        ):

            for weighting in TonalWeighting:

                windows = analyze_windows(
                    notes, verticals, mapping,
                    width=2,
                    advance=1,
                    weighting=weighting,
                )

                self.assertEqual(len(windows), 3)

                for window in windows:

                    evidence = window.interpretation

                    direct = collect_evidence(
                        notes, verticals,
                        start_tick=evidence.start_tick,
                        end_tick=evidence.end_tick,
                        weighting=weighting,
                    )

                    self.assertEqual(evidence, direct)

    def test_distributed_weights_randomized_parity(self):
        import random
        from midi_studio.score.tonality import _vertical_measure_weights

        rng = random.Random(704)
        for _ in range(100):
            total = rng.randrange(100, 1500)
            mapping = build_measure_map(121, total, [
                (0, 3, 8), (total // 2, 5, 16),
            ])
            rows = []
            for _ in range(40):
                start = rng.randrange(total)
                rows.append((rng.randrange(16), rng.randrange(128),
                             start, rng.randrange(1, total-start+1)))
            notes = make_notes(rows)
            verticals = reconstruct_verticals(notes, mapping)
            expected = tuple(collect_evidence(
                notes, verticals, start_tick=m.start_tick,
                end_tick=m.end_tick,
            ).weights for m in mapping.measures)
            self.assertEqual(_vertical_measure_weights(
                iter(verticals), mapping.measures), expected)

    def test_distributed_windows_fractional_meter_parity(self):
        mapping = build_measure_map(121, 1200, [(0, 3, 8), (401, 5, 16)])
        notes = make_notes([(0, 60, 0, 1200), (1, 64, 100, 700),
                            (9, 38, 50, 300), (2, 67, 401, 799)])
        verticals = reconstruct_verticals(notes, mapping)
        with patch("midi_studio.score.tonality.interpret_evidence",
                   side_effect=lambda e: e):
            for weighting in TonalWeighting:
                windows = analyze_windows(notes, iter(verticals), mapping,
                                          width=3, advance=2, weighting=weighting)
                for w in windows:
                    e = w.interpretation
                    self.assertEqual(e, collect_evidence(
                        notes, verticals, start_tick=e.start_tick,
                        end_tick=e.end_tick, weighting=weighting))

    def test_short_score_window(self):

        notes, verticals, mapping = fixture([])

        windows = analyze_windows(
            notes, verticals, mapping,
            width=8,
        )

        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0].start_bar_1, 1)
        self.assertEqual(windows[0].end_bar_1, 1)

    def test_invalid_window_arguments(self):

        notes, verticals, mapping = fixture([])

        for width, advance in ((0, 1), (8, 0), (-1, 1)):

            with self.assertRaises(ValueError):

                analyze_windows(
                    notes, verticals, mapping,
                    width=width,
                    advance=advance,
                )

    def test_source_preservation(self):

        notes, verticals, mapping = fixture([
            (0, 60, 0, 480),
            (1, 64, 0, 480),
        ])

        before = notes.copy()

        analyze_global(notes, verticals, mapping)

        np.testing.assert_array_equal(notes, before)

    def test_lazy_headless_import(self):

        code = """
import sys

from midi_studio.score.tonality import analyze_global

unexpected = [
    name for name in sys.modules
    if name.startswith((
        "music21",
        "PySide",
        "PyQt",
        "midi_studio.audio",
        "midi_studio.engine",
        "midi_studio.ui",
    ))
    or name == "midi_studio.models"
]

assert not unexpected, unexpected
"""

        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
        )

        self.assertEqual(
            result.returncode, 0,
            result.stdout + result.stderr,
        )


if __name__ == "__main__":
    unittest.main()
