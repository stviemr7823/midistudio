import json
import os
import shutil
import tempfile
import unittest

from dataclasses import replace
from pathlib import Path

from midi_studio.audio.models import SynthConfig
from midi_studio.audio.render_identity import (
    DryRenderSettings,
    identify_dry_render,
    fingerprint_file,
)


class RenderIdentityTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.root = Path(self.tmp.name)
        self.midi = self.root/"fixture.mid"
        self.sf1 = self.root/"a.sf2"
        self.sf2 = self.root/"b.sf2"

        self.midi.write_bytes(b"midi fixture")
        self.sf1.write_bytes(b"soundfont A")
        self.sf2.write_bytes(b"soundfont B")

        self.synth = SynthConfig(
            soundfonts=[str(self.sf1),str(self.sf2)]
        )

    def identity(self, synth=None, version="2.4.8", midi=None):
        return identify_dry_render(
            midi or self.midi,
            synth or self.synth,
            version,
        )

    def test_repeat_identity(self):
        self.assertEqual(
            self.identity().key,
            self.identity().key,
        )

    def test_path_independence(self):
        other = self.root/"other"
        other.mkdir()

        m = other/"different.mid"
        a = other/"different-a.sf2"
        b = other/"different-b.sf2"

        shutil.copyfile(self.midi,m)
        shutil.copyfile(self.sf1,a)
        shutil.copyfile(self.sf2,b)

        synth = replace(
            self.synth,
            soundfonts=[str(a),str(b)],
        )

        x = self.identity()
        y = self.identity(synth,midi=m)

        self.assertEqual(x.key,y.key)
        self.assertNotEqual(
            x.metadata()["provenance"],
            y.metadata()["provenance"],
        )

    def test_soundfont_order(self):
        x = self.identity()

        y = self.identity(replace(
            self.synth,
            soundfonts=list(reversed(self.synth.soundfonts)),
        ))

        self.assertNotEqual(x.key,y.key)

    def test_soundfont_content_change(self):
        x = self.identity()
        old = self.sf1.stat()

        self.sf1.write_bytes(b"soundfont X")

        os.utime(
            self.sf1,
            ns=(old.st_atime_ns,old.st_mtime_ns),
        )

        self.assertEqual(
            self.sf1.stat().st_size,old.st_size
        )

        self.assertNotEqual(x.key,self.identity().key)

    def test_midi_content_change(self):
        x = self.identity()
        self.midi.write_bytes(b"other source")
        self.assertNotEqual(x.key,self.identity().key)

    def test_renderer_version(self):
        self.assertNotEqual(
            self.identity().key,
            self.identity(version="2.5.0").key,
        )

    def test_synthesis_settings(self):
        base = self.identity().key

        variants = (
            dict(sample_rate=48000),
            dict(gain=.1),
            dict(polyphony=512),
            dict(bank_mode="gs"),
            dict(min_note_length_ms=20),
            dict(midi_channels=32),
            dict(dynamic_sample_loading=True),
        )

        for change in variants:
            with self.subTest(change=change):
                s = replace(self.synth,**change)
                self.assertNotEqual(base,self.identity(s).key)

    def test_gain_command_precision(self):
        a = self.identity(
            replace(self.synth,gain=.2)
        )
        b = self.identity(
            replace(self.synth,gain=.2000000001)
        )
        self.assertEqual(a.key,b.key)

    def test_effects_ignored(self):
        x = self.identity()
        self.synth.reverb.enabled = False
        self.synth.chorus.enabled = False
        self.synth.reverb.room_size = .8
        self.synth.chorus.depth_ms = 4.0
        self.assertEqual(x.key,self.identity().key)

    def test_dry_configuration(self):
        x = self.identity()
        dry = x.synth_config()

        self.assertFalse(dry.reverb.enabled)
        self.assertFalse(dry.chorus.enabled)

        self.assertEqual(
            dry.soundfonts,self.synth.soundfonts
        )

        self.assertTrue(self.synth.reverb.enabled)
        self.assertTrue(self.synth.chorus.enabled)

    def test_snapshot_independent_of_mutation(self):
        x = self.identity()
        key = x.key

        self.synth.soundfonts.reverse()
        self.synth.gain = .9

        self.assertEqual(x.key,key)
        self.assertEqual(x.synth_config().gain,.2)
        self.assertEqual(
            x.synth_config().soundfonts[0],
            str(self.sf1),
        )

    def test_output_options(self):
        o = DryRenderSettings.render_options(
            self.root,"-analysis"
        )

        self.assertEqual(o.file_type,"wav")
        self.assertEqual(o.sample_format,"s16")
        self.assertEqual(o.endian,"little")
        self.assertEqual(o.extra_args,"")

    def test_metadata_serialization(self):
        x = self.identity()
        metadata = json.loads(json.dumps(x.metadata()))

        self.assertEqual(metadata["key"],x.key)
        self.assertFalse(
            metadata["identity"]["effects"]["reverb"]
        )

    def test_missing_input(self):
        self.sf1.unlink()
        with self.assertRaises(FileNotFoundError):
            self.identity()

    def test_empty_soundfont_stack(self):
        with self.assertRaises(ValueError):
            self.identity(
                replace(self.synth,soundfonts=[])
            )

    def test_missing_renderer_version(self):
        with self.assertRaises(ValueError):
            self.identity(version=" ")

    def test_invalid_settings(self):
        for values in (
            dict(sample_rate=0),
            dict(gain=float("nan")),
            dict(gain=-1),
            dict(polyphony=0),
            dict(midi_channels=15),
        ):
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    DryRenderSettings(**values)

    def test_verify_unchanged_inputs(self):
        self.assertTrue(self.identity().verify_inputs())

    def test_verify_changed_inputs(self):
        identity = self.identity()
        self.sf2.write_bytes(b"changed soundfont")

        with self.assertRaises(RuntimeError):
            identity.verify_inputs()

    def test_fingerprint(self):
        fp = fingerprint_file(self.midi)
        self.assertEqual(len(fp.sha256),64)
        self.assertEqual(fp.size,self.midi.stat().st_size)


if __name__ == "__main__":
    unittest.main()
