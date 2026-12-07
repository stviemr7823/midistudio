import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from PySide6.QtCore import QCoreApplication
from midi_studio.audio.models import SynthConfig, RenderOptions
from midi_studio.audio.patch_assignments import PatchAssignments, PatchAssignment
from midi_studio.render.batch_runner import BatchRenderRunner

class RenderPatchQueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def test_mixed_queue_and_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            r = BatchRenderRunner()
            r._capacity_config = lambda m, s: s
            r._run_process = Mock()
            self.addCleanup(r._finish, 'cleanup')
            a = PatchAssignments((PatchAssignment(0, 'piano.sf2', 0, 0),))
            opts = RenderOptions(out_dir=d, patch_assignments={str(Path('active.mid').resolve()): a},
                                 patch_soundfonts=('playback.sf2',))
            with patch('midi_studio.render.batch_runner.find_fluidsynth_cli', return_value='fluidsynth'):
                self.assertTrue(r.start_batch(['active.mid', 'other.mid'], SynthConfig(soundfonts=['render.sf2']), opts))
            args = r._run_process.call_args.args[1]
            self.assertIn('midi_studio.render.ladspa_worker', args)
            opts.patch_assignments.clear()
            spec = json.loads(Path(args[-1]).read_text())
            self.assertEqual(spec['patch_assignments'], a.to_dict())
            self.assertEqual(spec['synth']['soundfonts'], ['playback.sf2'])
            self.assertIsNone(r._queue[0].worker_spec)
            self.assertIn('render.sf2', r._queue[0].fs_args)

    def test_native_extra_args_rejected(self):
        r = BatchRenderRunner()
        r._capacity_config = lambda m, s: s
        r._run_process = Mock()
        a = PatchAssignments((PatchAssignment(0, 'piano.sf2', 0, 0),))
        opts = RenderOptions(extra_args='-v', patch_assignments={str(Path('a.mid').resolve()): a})
        with patch('midi_studio.render.batch_runner.find_fluidsynth_cli', return_value='fluidsynth'):
            self.assertFalse(r.start_batch(['a.mid'], SynthConfig(), opts))
        r._run_process.assert_not_called()
