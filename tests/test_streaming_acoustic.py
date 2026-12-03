import tempfile
import unittest
import wave

from fractions import Fraction
from pathlib import Path

import numpy as np

from midi_studio.audio.pcm_measurement import (
    Accumulator,
    describe,
    streaming,
    measure_extent,
    measure_partition,
)

from midi_studio.audio.acoustic_chronology import (
    ExactClock,
    regions,
)

from midi_studio.audio.spectral_measurement import (
    SpectralPlan,
    analyze,
    BANDS,
    NFFT,
)

from midi_studio.midi.source import build_tempo_timeline
from midi_studio.midi.measure_map import build_measure_map


class StreamingAcousticTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def wav(self,samples,rate=44100):

        path = self.root/"fixture.wav"

        with wave.open(str(path),"wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(
                np.asarray(
                    samples,dtype="<i2"
                ).tobytes()
            )

        return path

    def clock(self,events=(),tpb=480):

        return ExactClock(
            build_tempo_timeline(
                list(events),tpb
            ),
            tpb,
        )

    def test_integer_accumulator(self):

        a = Accumulator()

        a.add(np.array([
            [-32768,32767],
            [0,0],
            [8192,-8192],
        ],dtype=np.int16))

        record = a.record()

        self.assertEqual(record["frames"],3)
        self.assertEqual(
            record["peaks"],[32768,32767]
        )
        self.assertEqual(
            record["full_scale"],[1,1]
        )
        self.assertEqual(
            record["zero_samples"],[1,1]
        )
        self.assertEqual(
            record["squares"],
            [
                32768**2+8192**2,
                32767**2+8192**2,
            ],
        )

    def test_streaming_buffer_independence(self):

        rng = np.random.default_rng(731)

        samples = rng.integers(
            -32768,32768,
            size=(19037,2),
            dtype=np.int16,
        )

        path = self.wav(samples,11025)

        a = streaming(path,257)
        b = streaming(path,65536)

        self.assertEqual(a,b)
        self.assertEqual(
            a["frames"],len(samples)
        )

    def test_opposite_phase_energy(self):

        a = Accumulator()

        a.add(np.tile(
            [8192,-8192],(137,1)
        ).astype(np.int16))

        self.assertEqual(
            describe(a.record())["rms"],
            .25,
        )

    def test_silence(self):

        path = self.wav(
            np.zeros((137,2),dtype=np.int16)
        )

        result = streaming(path,17)

        levels = describe(result["overall"])

        self.assertEqual(levels["rms"],0)
        self.assertIsNone(levels["rms_dbfs"])

    def test_exact_tempo_changes(self):

        clock = self.clock([
            (0,500000),
            (480,1000000),
        ])

        self.assertEqual(
            clock.seconds(960),Fraction(3,2)
        )

        self.assertEqual(
            clock.frame(960,44100),66150
        )

    def test_fractional_measure_boundary(self):

        clock = self.clock(tpb=101)

        mm = build_measure_map(
            101,400,[(0,3,8)]
        )

        self.assertEqual(
            mm.measures[0].end_tick,
            Fraction(303,2),
        )

        self.assertEqual(
            clock.frame(
                mm.measures[0].end_tick,11025
            ),
            8269,
        )

    def test_post_midi_partition(self):

        clock = self.clock()

        mm = build_measure_map(480,3840)

        rows = regions(
            clock,mm,8000,32137
        )

        self.assertEqual(
            rows[-1]["kind"],"post_midi"
        )

        self.assertEqual(
            rows[-1]["frames"],137
        )

    def test_short_audio_rejected(self):

        mm = build_measure_map(480,1920)

        with self.assertRaises(ValueError):
            regions(
                self.clock(),mm,8000,15999
            )

    def test_measurement_partition(self):

        samples = np.concatenate([
            np.full(
                (16000,2),8192,dtype=np.int16
            ),
            np.full(
                (16000,2),-16384,dtype=np.int16
            ),
            np.zeros((137,2),dtype=np.int16),
        ])

        path = self.wav(samples,8000)

        rows = regions(
            self.clock(),
            build_measure_map(480,3840),
            8000,
            len(samples),
        )

        result = measure_partition(
            path,rows,257
        )

        self.assertEqual(
            result["regions"][0]["measurements"]["rms"],
            .25,
        )

        self.assertEqual(
            result["regions"][1]["measurements"]["rms"],
            .5,
        )

        self.assertEqual(
            result["post_midi"]["rms"],0
        )

        self.assertEqual(
            result["overall_statistics"],
            streaming(path,4096)["overall"],
        )

        selected = measure_extent(
            path,16000,32000,1024
        )

        self.assertEqual(
            selected["statistics"],
            result["regions"][1]["statistics"],
        )

    def test_invalid_extent(self):

        path = self.wav(
            np.zeros((100,2),dtype=np.int16)
        )

        for start,end in (
            (-1,50),(10,9),(0,101)
        ):

            with self.subTest(start=start,end=end):
                with self.assertRaises(ValueError):
                    measure_extent(path,start,end)

    def test_incomplete_partition(self):

        path = self.wav(
            np.zeros((100,2),dtype=np.int16)
        )

        with self.assertRaises(ValueError):

            measure_partition(path,[{
                "kind":"measure",
                "start_frame":0,
                "end_frame":99,
            }])

    def test_fft_energy(self):

        plan = SpectralPlan(44100)

        samples = np.full(
            (NFFT,2),8192,dtype=np.int16
        )

        energy,error = plan.measure(samples)

        np.testing.assert_allclose(
            energy.sum(axis=0),
            [.0625,.0625],
            rtol=1e-11,
        )

        self.assertLess(error,1e-12)

    def test_fft_band_witnesses(self):

        t = np.arange(NFFT*3)/44100

        for band,frequency in zip(
            BANDS,
            (32,125,375,1000,3000,5000,8000),
        ):

            with self.subTest(band=band):

                tone = np.rint(
                    16384*np.sin(
                        2*np.pi*frequency*t
                    )
                ).astype(np.int16)

                path = self.wav(
                    np.column_stack((tone,-tone))
                )

                rows = [{
                    "kind":"measure",
                    "start_frame":0,
                    "end_frame":len(tone),
                }]

                a = analyze(path,rows,257)
                b = analyze(path,rows,65536)

                self.assertEqual(a,b)

                self.assertGreater(
                    a["overall"]["band_fraction"][band],
                    .9,
                )

    def test_fft_silence(self):

        path = self.wav(
            np.zeros((137,2),dtype=np.int16)
        )

        result = analyze(path,[{
            "kind":"measure",
            "start_frame":0,
            "end_frame":137,
        }],17)

        self.assertEqual(
            result["window_count"],1
        )

        self.assertIsNone(
            result["overall"]["band_fraction"]
        )


if __name__ == "__main__":
    unittest.main()
