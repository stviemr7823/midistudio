import unittest
from PySide6.QtWidgets import QApplication, QDialog
from midi_studio.midi.metadata import MidiMetadata
from midi_studio.ui.metadata_dialog import MetadataDialog


class MetadataDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_initial_values_and_noop(self):
        dialog = MetadataDialog(MidiMetadata(composer="Example", comments="One\nTwo"))
        self.assertEqual(dialog.fields["composer"].text(), "Example")
        self.assertEqual(dialog.fields["comments"].toPlainText(), "One\nTwo")
        self.assertEqual(dialog.changes(), {})

    def test_changes_and_clearing(self):
        dialog = MetadataDialog(MidiMetadata(title="Old", arranger="Name"))
        dialog.fields["title"].setText("New")
        dialog.fields["arranger"].clear()
        dialog.fields["comments"].setPlainText("A\nB")
        self.assertEqual(dialog.changes(), {"title": "New", "arranger": "", "comments": "A\nB"})

    def test_cancel_does_not_mutate_metadata(self):
        original = MidiMetadata(composer="Original")
        dialog = MetadataDialog(original)
        dialog.fields["composer"].setText("Changed")
        dialog.reject()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
        self.assertEqual(original.composer, "Original")
