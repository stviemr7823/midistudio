import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import mido
from midi_studio.ui import main_window as main
from midi_studio.midi.working_copy import WorkingMidi
from midi_studio.engine.midi_reader import analyze_midi


class SaveMenuTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'original.mid'
        midi = mido.MidiFile()
        track = midi.add_track()
        track.append(mido.Message('note_on', note=60, velocity=64))
        track.append(mido.Message('note_off', note=60, time=480))
        midi.save(self.path)
        self.owner = WorkingMidi(self.path)
        self.addCleanup(self.owner.close)
        self.original = self.path.read_bytes()
        self.owner.edit(lambda m: m.tracks[0].insert(0, mido.MetaMessage('text', text='Composer: Test')))
        self.doc = analyze_midi(self.owner.working_path)
        self.fake = SimpleNamespace(_patch_allowed=lambda: True, _working_midi=self.owner,
            active_doc=self.doc, batch_runner=Mock(), analysis_panel=Mock(),
            setWindowTitle=Mock(), _remember_midi=Mock(), log=Mock())

    def test_overwrite_cancel(self):
        with patch.object(main.QMessageBox, 'question', return_value=main.QMessageBox.StandardButton.Cancel):
            self.assertFalse(main.MainWindow._save_midi(self.fake))
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertTrue(self.owner.dirty)

    def test_confirmed_save(self):
        with patch.object(main.QMessageBox, 'question', return_value=main.QMessageBox.StandardButton.Yes) as ask:
            self.assertTrue(main.MainWindow._save_midi(self.fake))
            ask.assert_called_once()
        self.assertEqual(self.path.read_bytes(), self.owner.working_path.read_bytes())
        self.assertFalse(self.owner.dirty)

    def test_save_as_preserves_internal_path(self):
        target = self.path.with_name('new.mid')
        internal = self.doc.filepath
        prepared = self.doc.prepared_analysis
        with patch.object(main.QMessageBox, 'question') as ask:
            self.assertTrue(main.MainWindow._save_midi(self.fake, target))
            ask.assert_not_called()
        self.assertEqual(self.doc.filepath, internal)
        self.assertEqual(self.doc.display_path, target)
        self.assertIs(self.doc.prepared_analysis, prepared)
        self.assertEqual(self.fake.batch_runner.active_source_path, target)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertFalse(self.owner.dirty)

    def test_clean_save_no_confirmation(self):
        self.owner.revert()
        with patch.object(main.QMessageBox, 'question') as ask:
            self.assertTrue(main.MainWindow._save_midi(self.fake))
            ask.assert_not_called()
