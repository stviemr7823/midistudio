import json
import tempfile
import unittest
import wave

from dataclasses import replace
from pathlib import Path

from midi_studio.audio.models import SynthConfig
from midi_studio.audio.render_identity import identify_dry_render
from midi_studio.audio.dry_wav_cache import (
    AnalyticalRenderCache,
    inspect_analytical_wav,
)


def write_fixture(
    path,
    *,
    rate=44100,
    channels=2,
    width=2,
    frames=1024,
):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(width)
        wf.setframerate(rate)
        wf.writeframes(
            b"\x00" * frames * channels * width
        )


class AnalyticalCacheTests(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        self.root = Path(tmp.name)
        self.midi = self.root / "fixture.mid"
        self.sf = self.root / "fixture.sf2"

        self.midi.write_bytes(b"MIDI fixture")
        self.sf.write_bytes(b"SoundFont fixture")

        self.synth = SynthConfig(
            soundfonts=[str(self.sf)]
        )

        self.identity = identify_dry_render(
            self.midi,self.synth,"2.4.8"
        )

        self.cache = AnalyticalRenderCache(
            self.root / "cache"
        )

        self.calls = 0

    def render(self,path):
        self.calls += 1
        write_fixture(path)

    def request(self):
        return self.cache.get_or_render(
            self.identity,self.render
        )

    def assert_no_temporary_entries(self):
        self.assertEqual(
            [
                p.name
                for p in self.cache.cache_dir.iterdir()
                if p.name.startswith(".")
                and p.name != ".locks"
            ],
            [],
        )

    def test_initial_miss_then_hit(self):
        first = self.request()
        second = self.request()

        self.assertFalse(first.cache_hit)
        self.assertTrue(second.cache_hit)
        self.assertEqual(self.calls,1)
        self.assertEqual(first.audio_path,second.audio_path)
        self.assertEqual(first.evidence,second.evidence)

    def test_persistent_reuse(self):
        first = self.request()

        reopened = AnalyticalRenderCache(
            self.root / "cache"
        )

        second = reopened.get_or_render(
            self.identity,self.render
        )

        self.assertTrue(second.cache_hit)
        self.assertEqual(first.evidence,second.evidence)
        self.assertEqual(self.calls,1)

    def test_metadata_and_evidence(self):
        r = self.request()
        metadata = json.loads(
            r.metadata_path.read_text()
        )

        self.assertEqual(
            metadata["identity"],
            self.identity.payload(),
        )
        self.assertEqual(r.evidence.frames,1024)
        self.assertEqual(r.evidence.pcm_bytes,4096)
        self.assertAlmostEqual(
            r.evidence.duration_seconds,1024/44100
        )
        self.assertEqual(
            metadata["audio"]["file_sha256"],
            r.evidence.file_sha256,
        )

    def test_invalid_wav_repaired(self):
        r = self.request()
        r.audio_path.write_bytes(b"Not a WAV"*100)

        self.assertIsNone(
            self.cache.lookup(self.identity)
        )

        repaired = self.request()

        self.assertFalse(repaired.cache_hit)
        self.assertEqual(self.calls,2)

    def test_truncated_payload_rejected(self):
        r = self.request()

        with r.audio_path.open("r+b") as f:
            f.truncate(r.evidence.file_bytes-4)

        with self.assertRaises(ValueError):
            inspect_analytical_wav(r.audio_path,44100)

        self.assertIsNone(
            self.cache.lookup(self.identity)
        )

    def test_pcm_tampering_rejected(self):
        r = self.request()

        with r.audio_path.open("r+b") as f:
            f.seek(-2,2)
            f.write(b"\x01\x00")

        # Still structurally valid, but no longer identical.
        inspect_analytical_wav(r.audio_path,44100)

        self.assertIsNone(
            self.cache.lookup(self.identity)
        )

        self.assertFalse(self.request().cache_hit)
        self.assertEqual(self.calls,2)

    def test_metadata_tampering_rejected(self):
        r = self.request()

        m = json.loads(r.metadata_path.read_text())
        m["identity"]["effects"]["reverb"] = True
        r.metadata_path.write_text(json.dumps(m))

        self.assertIsNone(
            self.cache.lookup(self.identity)
        )

    def test_missing_metadata_repaired(self):
        r = self.request()
        r.metadata_path.unlink()

        self.assertIsNone(
            self.cache.lookup(self.identity)
        )

        self.assertFalse(self.request().cache_hit)
        self.assertEqual(self.calls,2)

    def test_invalid_formats_not_published(self):
        for changes in (
            dict(rate=48000),
            dict(channels=1),
            dict(width=3),
            dict(frames=0),
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    self.cache.get_or_render(
                        self.identity,
                        lambda p: write_fixture(p,**changes),
                    )

                self.assertFalse(
                    self.cache.entry_path(
                        self.identity
                    ).exists()
                )
                self.assert_no_temporary_entries()

    def test_failed_render_not_published(self):
        def fail(path):
            path.write_bytes(b"partial"*100)
            raise RuntimeError("render failed")

        with self.assertRaisesRegex(
            RuntimeError,"render failed"
        ):
            self.cache.get_or_render(
                self.identity,fail
            )

        self.assertFalse(
            self.cache.entry_path(self.identity).exists()
        )
        self.assert_no_temporary_entries()

    def test_input_change_during_render(self):
        def change(path):
            write_fixture(path)
            self.sf.write_bytes(b"changed SoundFont")

        with self.assertRaisesRegex(
            RuntimeError,"SoundFont content changed"
        ):
            self.cache.get_or_render(
                self.identity,change
            )

        self.assertFalse(
            self.cache.entry_path(self.identity).exists()
        )
        self.assert_no_temporary_entries()

    def test_stale_identity_rejected_on_hit(self):
        self.request()
        self.midi.write_bytes(b"changed MIDI")

        with self.assertRaisesRegex(
            RuntimeError,"MIDI content changed"
        ):
            self.request()

        self.assertEqual(self.calls,1)

    def test_alternative_rate_separate_entry(self):
        first = self.request()

        other = identify_dry_render(
            self.midi,
            replace(self.synth,sample_rate=48000),
            "2.4.8",
        )

        second = self.cache.get_or_render(
            other,
            lambda p: write_fixture(p,rate=48000),
        )

        self.assertNotEqual(
            first.audio_path,second.audio_path
        )
        self.assertEqual(second.evidence.sample_rate,48000)

        self.assertTrue(
            self.cache.lookup(self.identity).cache_hit
        )

    def test_legacy_entry_not_reused(self):
        legacy = (
            self.root / "cache" /
            (self.identity.key+".wav")
        )

        write_fixture(legacy)

        self.assertIsNone(
            self.cache.lookup(self.identity)
        )

        r = self.request()

        self.assertFalse(r.cache_hit)
        self.assertTrue(legacy.exists())
        self.assertNotEqual(r.audio_path,legacy)


if __name__ == "__main__":
    unittest.main()
