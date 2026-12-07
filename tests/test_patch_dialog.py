import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from midi_studio.audio.models import PresetEntry
from midi_studio.audio.patch_assignments import (
    PatchAssignment,
)
from midi_studio.ui.patch_dialog import PatchDialog


class PatchDialogTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = (
            QApplication.instance()
            or QApplication([])
        )

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        root = Path(self.temp.name)
        self.a = root / "piano.sf2"
        self.b = root / "orchestra.sf2"

        self.a.touch()
        self.b.touch()

        def inspect(path):
            path = Path(path)

            if path == self.a:
                return [
                    PresetEntry(
                        0, 0, "Grand Piano", path
                    ),
                ]

            return [
                PresetEntry(0, 40, "Violin", path),
                PresetEntry(0, 42, "Cello", path),
                PresetEntry(128, 0, "Drums", path),
            ]

        mock = patch(
            "midi_studio.ui.patch_dialog.inspect_bank",
            side_effect=inspect,
        )

        self.inspector = mock.start()
        self.addCleanup(mock.stop)

    def dialog(self, current=None, channel=0):
        d = PatchDialog(
            channel,
            [self.a, self.b],
            current,
        )
        self.addCleanup(d.close)
        return d

    def select_font(self, d, path):
        d.soundfont.setCurrentIndex(
            d.soundfont.findData(str(path))
        )

    def test_default(self):
        d = self.dialog()
        self.assertIsNone(d.assignment())
        self.assertTrue(d.ok_button.isEnabled())
        self.assertFalse(d.bank.isEnabled())
        self.assertFalse(d.instrument.isEnabled())

    def test_registered_fonts(self):
        d = self.dialog()
        self.assertEqual(d.soundfont.count(), 3)

    def test_piano_selection(self):
        d = self.dialog()
        self.select_font(d, self.a)

        self.assertEqual(
            d.assignment(),
            PatchAssignment(0, str(self.a), 0, 0),
        )

    def test_orchestral_selection(self):
        d = self.dialog(channel=1)
        self.select_font(d, self.b)

        d.instrument.setCurrentIndex(
            d.instrument.findData(42)
        )

        self.assertEqual(
            d.assignment(),
            PatchAssignment(1, str(self.b), 0, 42),
        )

    def test_percussion_bank(self):
        d = self.dialog(channel=9)
        self.select_font(d, self.b)

        d.bank.setCurrentIndex(
            d.bank.findData(128)
        )

        self.assertEqual(
            d.assignment(),
            PatchAssignment(9, str(self.b), 128, 0),
        )

    def test_restore_current(self):
        current = PatchAssignment(
            2, str(self.b), 0, 42
        )

        d = self.dialog(current, channel=2)
        self.assertEqual(d.assignment(), current)

    def test_restore_default(self):
        d = self.dialog()
        self.select_font(d, self.a)
        d.soundfont.setCurrentIndex(0)

        self.assertIsNone(d.assignment())

    def test_missing_file(self):
        self.a.unlink()
        d = self.dialog()
        self.select_font(d, self.a)

        self.assertFalse(d.ok_button.isEnabled())

    def test_inspection_failure(self):
        self.inspector.side_effect = ValueError(
            "Invalid SoundFont"
        )

        d = self.dialog()
        self.select_font(d, self.a)

        self.assertFalse(d.ok_button.isEnabled())
        self.assertIn(
            "Invalid SoundFont",
            d.status.text(),
        )

    def test_inspection_cached(self):
        d = self.dialog()
        self.select_font(d, self.a)
        self.select_font(d, self.b)
        self.select_font(d, self.a)

        self.assertEqual(
            self.inspector.call_count, 2
        )

    def test_removed_registration(self):
        d = self.dialog(PatchAssignment(
            0,
            str(Path(self.temp.name) / "removed.sf2"),
            0, 0,
        ))

        self.assertFalse(d.ok_button.isEnabled())

        d.soundfont.setCurrentIndex(0)
        self.assertTrue(d.ok_button.isEnabled())

    def test_unavailable_existing_preset(self):
        d = self.dialog(PatchAssignment(
            0, str(self.a), 0, 99
        ))

        self.assertFalse(d.ok_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
