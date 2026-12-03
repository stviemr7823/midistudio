"""Regression protection for standalone PCM WAV I/O."""

import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from midi_studio.audio.wav_io import (
    read_wav_float64,
    write_wav_pcm16,
)


class WavIOTests(unittest.TestCase):

    def test_integer_pcm_widths(self):
        for width in (1, 2, 3, 4):
            with self.subTest(width=width):
                with tempfile.TemporaryDirectory() as d:
                    path = Path(d) / "fixture.wav"

                    if width == 1:
                        raw = bytes([0, 128, 192])
                    else:
                        scale = 1 << (width * 8 - 1)
                        raw = b"".join(
                            value.to_bytes(
                                width,
                                "little",
                                signed=True,
                            )
                            for value in (
                                -scale,
                                0,
                                scale // 2,
                            )
                        )

                    with wave.open(str(path), "wb") as w:
                        w.setnchannels(1)
                        w.setsampwidth(width)
                        w.setframerate(8000)
                        w.writeframes(raw)

                    original = path.read_bytes()

                    samples, rate = read_wav_float64(path)

                    self.assertEqual(rate, 8000)
                    self.assertEqual(samples.shape, (3, 1))
                    self.assertEqual(
                        samples.dtype, np.float64
                    )

                    np.testing.assert_array_equal(
                        samples[:, 0],
                        [-1.0, 0.0, 0.5],
                    )

                    self.assertEqual(
                        path.read_bytes(), original
                    )

    def test_stereo_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "stereo.wav"

            source = np.array([
                [-0.5, 0.25],
                [0.0, -0.25],
                [0.5, 0.75],
            ], dtype=np.float64)

            write_wav_pcm16(path, source, 44100)

            result, rate = read_wav_float64(path)

            self.assertEqual(rate, 44100)
            self.assertEqual(result.shape, source.shape)

            np.testing.assert_allclose(
                result,
                source,
                atol=2 / 32768,
                rtol=0,
            )

    def test_empty_wav(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "empty.wav"

            with wave.open(str(path), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(44100)
                w.writeframes(b"")

            samples, rate = read_wav_float64(path)

            self.assertEqual(samples.shape, (0, 2))
            self.assertEqual(rate, 44100)

    def test_legacy_import_compatibility(self):
        from midi_studio.engine import post_fx

        self.assertIs(
            post_fx.read_wav_float64,
            read_wav_float64,
        )

        self.assertIs(
            post_fx.write_wav_pcm16,
            write_wav_pcm16,
        )


if __name__ == "__main__":
    unittest.main()
