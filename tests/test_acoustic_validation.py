import tempfile
import unittest
import wave

from pathlib import Path

import numpy as np

from midi_studio.audio.pcm_measurement import (
    streaming,
    measure_extent,
    measure_partition,
)

from midi_studio.audio.acoustic_chronology import (
    validate_regions,
)

from midi_studio.audio.spectral_measurement import (
    analyze,
)

from midi_studio.audio.channel_attribution import (
    read_passage,
    spectral_passage,
)


class AcousticValidationTests(unittest.TestCase):

    def setUp(self):

        temporary = tempfile.TemporaryDirectory()

        self.addCleanup(temporary.cleanup)

        self.root = Path(temporary.name)

    def wav(
        self,channels=2,width=2,
        frames=100,rate=44100
    ):

        path = self.root/"fixture.wav"

        with wave.open(str(path),"wb") as wf:

            wf.setnchannels(channels)
            wf.setsampwidth(width)
            wf.setframerate(rate)

            wf.writeframes(
                bytes(frames*channels*width)
            )

        return path

    def partition(self):

        return [{
            "kind":"measure",
            "start_frame":0,
            "end_frame":100,
            "frames":100,
        }]

    def test_pcm_mono_rejected(self):

        with self.assertRaises(ValueError):

            streaming(
                self.wav(channels=1),4096
            )

    def test_pcm_width_rejected(self):

        with self.assertRaises(ValueError):

            streaming(
                self.wav(width=1),4096
            )

    def test_pcm_truncation(self):

        path = self.wav()

        raw = path.read_bytes()
        path.write_bytes(raw[:-4])

        with self.assertRaises(ValueError):

            streaming(path,17)

    def test_invalid_fractional_extent(self):

        path = self.wav()

        with self.assertRaises(ValueError):

            measure_extent(path,0,10.5)

    def test_partition_gap(self):

        rows = [
            {
                "start_frame":0,
                "end_frame":50,
            },
            {
                "start_frame":51,
                "end_frame":100,
            },
        ]

        with self.assertRaises(ValueError):

            validate_regions(rows,100)

    def test_partition_overlap(self):

        rows = [
            {
                "start_frame":0,
                "end_frame":60,
            },
            {
                "start_frame":50,
                "end_frame":100,
            },
        ]

        with self.assertRaises(ValueError):

            validate_regions(rows,100)

    def test_partition_length(self):

        rows = self.partition()
        rows[0]["frames"] = 99

        with self.assertRaises(ValueError):

            validate_regions(rows,100)

    def test_zero_length_region(self):

        rows = [{
            "start_frame":0,
            "end_frame":0,
            "frames":0,
        },*self.partition()]

        validate_regions(rows,100)

    def test_spectral_incomplete_partition(self):

        path = self.wav()

        rows = [{
            "start_frame":0,
            "end_frame":99,
        }]

        with self.assertRaises(ValueError):

            analyze(path,rows,17)

    def test_spectral_hidden_gap(self):

        # A gap that would not contain an FFT
        # window center must still be rejected.

        path = self.wav()

        rows = [
            {
                "start_frame":0,
                "end_frame":50,
            },
            {
                "start_frame":51,
                "end_frame":100,
            },
        ]

        with self.assertRaises(ValueError):

            analyze(path,rows,17)

    def test_spectral_mono_rejected(self):

        path = self.wav(channels=1)

        with self.assertRaises(ValueError):

            analyze(path,self.partition())

    def test_partition_iterator(self):

        path = self.wav()

        rows = self.partition()

        a = measure_partition(path,rows)
        b = measure_partition(path,iter(rows))

        self.assertEqual(a,b)

        a = analyze(path,rows)
        b = analyze(path,iter(rows))

        self.assertEqual(a,b)

    def test_attribution_rate_mismatch(self):

        path = self.wav()

        for operation in (
            read_passage,spectral_passage
        ):

            with self.subTest(operation=operation):

                with self.assertRaises(ValueError):

                    operation(path,0,100,48000)

    def test_attribution_invalid_extent(self):

        path = self.wav()

        for operation in (
            read_passage,spectral_passage
        ):

            for start,end in (
                (-1,50),(0,101),(50,50)
            ):

                with self.subTest(
                    operation=operation,
                    start=start,end=end,
                ):

                    with self.assertRaises(ValueError):

                        operation(
                            path,start,end,44100
                        )


if __name__=="__main__":
    unittest.main()
