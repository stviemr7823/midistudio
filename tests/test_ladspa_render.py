import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from PySide6.QtCore import QCoreApplication
from midi_studio.render.batch_runner import BatchRenderRunner, _QueuedJob
from midi_studio.audio.models import SynthConfig, RenderOptions
from midi_studio.playback.ladspa_config import EffectsConfig

class LadspaRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def test_snapshot_and_dispatch(self):
        with tempfile.TemporaryDirectory() as d:
            r=BatchRenderRunner(); r._capacity_config=lambda m,s:s
            r._run_process=Mock()
            opts=RenderOptions(out_dir=d, effects=EffectsConfig(chain=('fast',)))
            try:
                with patch('midi_studio.render.batch_runner.find_fluidsynth_cli',return_value='fluidsynth'), patch('midi_studio.playback.fluid_ladspa.discover',return_value={'fast':'plugin.so'}):
                    self.assertTrue(r.start_batch(['a.mid','b.mid'],SynthConfig(soundfonts=['test.sf2']),opts))
                args=r._run_process.call_args.args[1]
                self.assertIn('midi_studio.render.ladspa_worker',args)
                first=json.loads(Path(args[-1]).read_text())
                opts.effects=EffectsConfig()
                second=json.loads(Path(r._queue[0].worker_spec).read_text())
                self.assertEqual(first['effects'],second['effects'])
                self.assertEqual(first['effects']['chain'],['fast'])
            finally: r._finish('test cleanup')

    def test_missing_plugin_rejected(self):
        r=BatchRenderRunner(); r._capacity_config=lambda m,s:s
        r._run_process=Mock()
        with patch('midi_studio.render.batch_runner.find_fluidsynth_cli',return_value='fluidsynth'), patch('midi_studio.playback.fluid_ladspa.discover',return_value={}):
            self.assertFalse(r.start_batch(['a.mid'],SynthConfig(),RenderOptions(effects=EffectsConfig(chain=('fast',)))))
        r._run_process.assert_not_called()

    def test_export_does_not_enter_dry_cache(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.wav'; p.touch()
            r=BatchRenderRunner(); r._active_options=RenderOptions(); r.dry_wav_cache=Mock(); r.analyze_rendered_wav=Mock(); r._next_job=Mock()
            r._complete_job(_QueuedJob('a.mid',[],str(p),str(p)),True)
            r.dry_wav_cache.make_key.assert_not_called()
            r.analyze_rendered_wav.assert_called_once()
