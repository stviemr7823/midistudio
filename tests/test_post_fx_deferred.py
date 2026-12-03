"""Regression protection for the reduced rendering and interface scope."""
import ast
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave

from midi_studio.render.batch_runner import BatchRenderRunner
from midi_studio.ui.main_window import MainWindow


class DeferredPostFxTests(unittest.TestCase):
    def test_rendered_wav_is_examined_without_modification(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'render.wav'
            with wave.open(str(path), 'wb') as wav:
                wav.setnchannels(1)
                wav.setsampwidth(3)
                wav.setframerate(8000)
                wav.writeframes(b'\x00\x00\x40' * 80)
            original = path.read_bytes()
            runner = SimpleNamespace(_active_doc=None, acoustic_ready=Mock())
            with patch('midi_studio.render.batch_runner.run_acoustic_checks', return_value=[]) as checks:
                BatchRenderRunner.analyze_rendered_wav(runner, 'test.mid', path)
            samples, rate = checks.call_args.args
            self.assertEqual(rate, 8000)
            self.assertEqual(samples.shape, (80, 1))
            self.assertTrue((samples == 0.5).all())
            self.assertEqual(path.read_bytes(), original)
            runner.acoustic_ready.emit.assert_called_once_with('test.mid', [])

    def test_synth_handler_updates_transport_and_live_synth(self):
        window = SimpleNamespace(transport=Mock(), live_player=Mock(), render_tabs=Mock())
        window.render_tabs.gain.value.return_value = 0.75
        config = object()
        window.render_tabs.to_synth_config.return_value = config
        MainWindow._on_synth_config_changed(window)
        window.transport.set_gain.assert_called_once_with(0.75)
        window.live_player.apply_synth_config.assert_called_once_with(config)

    def test_no_post_fx_controls_or_duplicate_handlers(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / 'midi_studio/ui/main_window.py').read_text()
        tree = ast.parse(source)
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'MainWindow')
        names = [n.name for n in cls.body if isinstance(n, ast.FunctionDef)]
        for name in ('_refresh_diagnostics', '_on_synth_config_changed'):
            self.assertEqual(names.count(name), 1)
        self.assertNotIn('post_fx', source)
        self.assertEqual(source.count('self.tabs.addTab(self.analysis_panel, "Musical Brief")'), 1)


if __name__ == '__main__':
    unittest.main()
