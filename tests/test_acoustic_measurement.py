"""Independent acoustic measurement regression tests."""

import subprocess
import sys
import unittest

import numpy as np

from midi_studio.audio.acoustic_measurement import (
    measure_waveform,
)


class AcousticMeasurementTests(unittest.TestCase):

    def test_invalid_and_empty_input(self):

        self.assertIsNone(
            measure_waveform(np.zeros(100), 0)
        )

        self.assertIsNone(
            measure_waveform(np.zeros(0), 8000)
        )

        self.assertIsNone(
            measure_waveform(np.zeros((10, 0)), 8000)
        )

    def test_silence(self):

        result = measure_waveform(
            np.zeros((8000, 2)), 8000
        )

        self.assertEqual(result.peak, 0.0)
        self.assertEqual(result.n_frames, 8000)
        self.assertEqual(result.blocks, [])

    def test_block_chronology(self):

        result = measure_waveform(
            np.full(4500, 0.2), 8000
        )

        self.assertEqual(
            [
                (b.start_frame, b.end_frame)
                for b in result.blocks
            ],
            [
                (0, 2000),
                (2000, 4000),
                (4000, 4500),
            ],
        )

        self.assertEqual(
            [b.time_sec for b in result.blocks],
            [0.0, 0.25, 0.5],
        )

    def test_peak_and_rms(self):

        sr = 8000

        t = np.arange(sr) / sr
        signal = 0.5 * np.sin(2 * np.pi * 1000 * t)

        result = measure_waveform(signal, sr)

        self.assertAlmostEqual(result.peak, 0.5)

        for block in result.blocks:

            self.assertAlmostEqual(
                block.rms_total,
                0.5 / np.sqrt(2),
            )

    def test_lowpass_ratio_contract(self):

        sr = 8000

        t = np.arange(sr) / sr

        low = measure_waveform(
            0.2 * np.sin(2 * np.pi * 80 * t),
            sr,
        )

        high = measure_waveform(
            0.2 * np.sin(2 * np.pi * 1000 * t),
            sr,
        )

        self.assertGreater(
            low.blocks[-1].low_ratio, 0.78
        )

        self.assertLess(
            high.blocks[-1].low_ratio, 0.78
        )

    def test_input_preservation(self):

        samples = np.random.default_rng(41).normal(
            0, 0.1, size=(8000, 2)
        )

        original = samples.copy()

        measure_waveform(samples, 8000)

        np.testing.assert_array_equal(
            samples, original
        )

    def test_headless_measurement_import(self):

        code = """
import sys

from midi_studio.audio.acoustic_measurement import measure_waveform

unwanted = [
    name for name in sys.modules
    if name.startswith((
        "midi_studio.engine",
        "midi_studio.midi",
        "midi_studio.score",
        "midi_studio.ui",
        "PySide",
        "PyQt",
        "music21",
        "scipy",
        "pyloudnorm",
    ))
    or name == "midi_studio.models"
]

assert not unwanted, unwanted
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
