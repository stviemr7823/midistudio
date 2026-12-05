import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import mido
from midi_studio.audio.models import SynthConfig
from midi_studio.audio.polyphony import effective_polyphony, capacity_config, file_capacity_config
from midi_studio.render.batch_runner import BatchRenderRunner

class AdaptivePolyphonyTests(unittest.TestCase):
    def test_floor_and_growth(self):
        self.assertEqual(effective_polyphony(256, 4), 256)
        self.assertEqual(effective_polyphony(256, 96), 384)
    def test_configured_capacity_preserved(self):
        self.assertEqual(effective_polyphony(1024, 96), 1024)
    def test_limit(self):
        self.assertEqual(effective_polyphony(256, 100000), 65535)
    def test_config_not_mutated(self):
        original = SynthConfig()
        revised = capacity_config(original, SimpleNamespace(peak_polyphony=100))
        self.assertEqual(revised.polyphony, 400)
        self.assertEqual(original.polyphony, 256)
    def test_external_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'dense.mid'
            midi = mido.MidiFile(type=0)
            track = midi.add_track()
            for note in range(100):
                track.append(mido.Message('note_on', note=note, velocity=80))
            for note in range(100):
                track.append(mido.Message('note_off', note=note, time=480 if note == 0 else 0))
            midi.save(str(p))
            self.assertEqual(file_capacity_config(SynthConfig(), p).polyphony, 400)
    def test_active_document_reuses_measurement(self):
        fake = SimpleNamespace(_active_doc=SimpleNamespace(filepath=Path('active.mid'), activity=SimpleNamespace(peak_polyphony=100)))
        with patch('midi_studio.render.batch_runner.file_capacity_config', side_effect=AssertionError('unexpected scan')):
            self.assertEqual(BatchRenderRunner._capacity_config(fake, 'active.mid', SynthConfig()).polyphony, 400)
