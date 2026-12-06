import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import mido
from midi_studio.midi.working_copy import WorkingMidi
from midi_studio.ui import main_window as main
from midi_studio.render.batch_runner import BatchRenderRunner

class RevertTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "original.mid"
        midi = mido.MidiFile()
        midi.add_track().append(mido.Message("note_on", note=60))
        midi.save(path)
        self.owner = WorkingMidi(path)
        self.addCleanup(self.owner.close)
        self.saved = path.read_bytes()
        self.owner.edit(lambda m: m.tracks[0].insert(0, mido.MetaMessage("text", text="Edited")))

    def test_validator_rejection(self):
        previous = self.owner.working_path.read_bytes()
        revision = self.owner.revision
        with self.assertRaises(ValueError):
            self.owner.revert(validate=Mock(side_effect=ValueError("reject")))
        self.assertEqual(self.owner.working_path.read_bytes(), previous)
        self.assertEqual(self.owner.revision, revision)
        self.assertTrue(self.owner.dirty)

    def test_validated_restore(self):
        validator = Mock(side_effect=lambda p: self.assertEqual(p.read_bytes(), self.saved))
        self.assertTrue(self.owner.revert(validate=validator))
        validator.assert_called_once()
        self.assertFalse(self.owner.dirty)
        self.assertEqual(self.owner.working_path.read_bytes(), self.saved)

    def test_cancel(self):
        fake = SimpleNamespace(_patch_allowed=lambda: True, _working_midi=self.owner)
        with patch.object(main.QMessageBox, "question", return_value=main.QMessageBox.StandardButton.Cancel):
            self.assertFalse(main.MainWindow._revert_midi(fake))
        self.assertTrue(self.owner.dirty)

    def test_render_name_active_only(self):
        runner = BatchRenderRunner()
        runner.set_active_document(SimpleNamespace(filepath=self.owner.working_path))
        runner.active_source_path = self.owner.source_path.with_name("renamed.mid")
        self.assertEqual(runner._output_stem(str(self.owner.working_path)), "renamed")
        self.assertIsNone(runner._output_stem(str(self.owner.source_path)))
