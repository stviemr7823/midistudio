import subprocess
import tempfile
import unittest

from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from midi_studio.audio.models import SynthConfig
from midi_studio.audio.render_identity import identify_dry_render
from midi_studio.audio.analytical_renderer import (
    AnalyticalRenderer,
    AnalyticalRenderError,
    build_analytical_command,
    renderer_version,
)
from test_analytical_cache import write_fixture


class AnalyticalRendererTests(unittest.TestCase):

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

        self.renderer = AnalyticalRenderer(
            self.root / "cache",
            executable="fixture-fluidsynth",
        )

        self.render_calls = []

    def fake_run(self,args,**kwargs):
        if "--version" in args:
            return subprocess.CompletedProcess(
                args,0,stdout="FluidSynth 2.4.8"
            )

        self.render_calls.append(args)

        destination = Path(args[args.index("-F")+1])
        rate = int(args[args.index("-r")+1])

        write_fixture(destination,rate=rate)

        return subprocess.CompletedProcess(args,0)

    def test_command_construction(self):
        identity = identify_dry_render(
            self.midi,self.synth,"FluidSynth 2.4.8"
        )

        target = self.root / "requested.wav"

        args = build_analytical_command(
            "fixture-fluidsynth",identity,target
        )

        expected = {
            "-R":"0",
            "-C":"0",
            "-r":"44100",
            "-g":"0.2",
            "-O":"s16",
            "-T":"wav",
            "-E":"little",
            "-F":str(target),
        }

        for flag,value in expected.items():
            self.assertEqual(
                args[args.index(flag)+1],value
            )

        self.assertEqual(
            args[-2:],[str(self.sf),str(self.midi)]
        )

    def test_realization_and_reuse(self):
        with patch(
            "midi_studio.audio.analytical_renderer.subprocess.run",
            side_effect=self.fake_run,
        ):
            first = self.renderer.realize(
                self.midi,self.synth
            )
            second = self.renderer.realize(
                self.midi,self.synth
            )

        self.assertFalse(first.cache_hit)
        self.assertTrue(second.cache_hit)
        self.assertEqual(first.audio_path,second.audio_path)
        self.assertEqual(len(self.render_calls),1)
        self.assertEqual(second.rendering_seconds,0)
        self.assertTrue(first.audio_path.is_file())

    def test_effects_do_not_invalidate_dry_audio(self):
        with patch(
            "midi_studio.audio.analytical_renderer.subprocess.run",
            side_effect=self.fake_run,
        ):
            first = self.renderer.realize(
                self.midi,self.synth
            )

            self.synth.reverb.enabled = False
            self.synth.chorus.enabled = False

            second = self.renderer.realize(
                self.midi,self.synth
            )

        self.assertEqual(
            first.identity.key,second.identity.key
        )
        self.assertTrue(second.cache_hit)
        self.assertEqual(len(self.render_calls),1)

    def test_playback_configuration_unchanged(self):
        with patch(
            "midi_studio.audio.analytical_renderer.subprocess.run",
            side_effect=self.fake_run,
        ):
            self.renderer.realize(
                self.midi,self.synth
            )

        self.assertTrue(self.synth.reverb.enabled)
        self.assertTrue(self.synth.chorus.enabled)
        self.assertEqual(
            self.synth.soundfonts,[str(self.sf)]
        )

    def test_alternative_rate(self):
        with patch(
            "midi_studio.audio.analytical_renderer.subprocess.run",
            side_effect=self.fake_run,
        ):
            first = self.renderer.realize(
                self.midi,self.synth
            )

            second = self.renderer.realize(
                self.midi,
                replace(self.synth,sample_rate=48000),
            )

        self.assertNotEqual(
            first.identity.key,second.identity.key
        )
        self.assertEqual(
            second.cached.evidence.sample_rate,48000
        )
        self.assertEqual(len(self.render_calls),2)

    def test_process_failure_not_published(self):
        def fail(args,**kwargs):
            if "--version" in args:
                return self.fake_run(args,**kwargs)

            kwargs["stdout"].write(b"fixture error")
            return subprocess.CompletedProcess(args,1)

        with patch(
            "midi_studio.audio.analytical_renderer.subprocess.run",
            side_effect=fail,
        ):
            with self.assertRaisesRegex(
                AnalyticalRenderError,"fixture error"
            ):
                self.renderer.realize(
                    self.midi,self.synth
                )

        self.assertEqual(
            list(self.renderer.cache.cache_dir.glob("*/audio.wav")),
            [],
        )

    def test_timeout_not_published(self):
        def timeout(args,**kwargs):
            if "--version" in args:
                return self.fake_run(args,**kwargs)

            raise subprocess.TimeoutExpired(
                args,kwargs["timeout"]
            )

        with patch(
            "midi_studio.audio.analytical_renderer.subprocess.run",
            side_effect=timeout,
        ):
            with self.assertRaisesRegex(
                AnalyticalRenderError,"timed out"
            ):
                self.renderer.realize(
                    self.midi,self.synth
                )

        self.assertEqual(
            list(self.renderer.cache.cache_dir.glob("*/audio.wav")),
            [],
        )

    def test_missing_output_not_published(self):
        def missing(args,**kwargs):
            if "--version" in args:
                return self.fake_run(args,**kwargs)

            return subprocess.CompletedProcess(args,0)

        with patch(
            "midi_studio.audio.analytical_renderer.subprocess.run",
            side_effect=missing,
        ):
            with self.assertRaisesRegex(
                AnalyticalRenderError,"no audio file"
            ):
                self.renderer.realize(
                    self.midi,self.synth
                )

    def test_version_failure(self):
        with patch(
            "midi_studio.audio.analytical_renderer.subprocess.run",
            return_value=subprocess.CompletedProcess(
                [],1,stdout=""
            ),
        ):
            with self.assertRaises(AnalyticalRenderError):
                renderer_version("fixture-fluidsynth")

    def test_invalid_timeout(self):
        for value in (0,-1,float("inf"),float("nan")):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    AnalyticalRenderer(
                        self.root,
                        executable="fixture-fluidsynth",
                        timeout_seconds=value,
                    )

    def test_missing_executable(self):
        with patch(
            "midi_studio.audio.analytical_renderer.find_fluidsynth_cli",
            return_value=None,
        ):
            with self.assertRaises(AnalyticalRenderError):
                AnalyticalRenderer(self.root)


if __name__ == "__main__":
    unittest.main()
