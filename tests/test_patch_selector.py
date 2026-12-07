import unittest
from types import SimpleNamespace
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from midi_studio.ui.channel_panel import ChannelPanel

class PatchSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.panel = ChannelPanel()
        self.addCleanup(self.panel.close)
        summary = SimpleNamespace(pitch_min=60, pitch_max=72, note_count=4,
            patch_missing=False, display_name="Violin", bank=0, program=40,
            gm_name="Violin", family="Strings")
        self.panel.set_document(SimpleNamespace(channels={2:summary, 9:summary}))
        self.row = self.panel._rows[2]
        self.events = []
        self.panel.patch_requested.connect(lambda ch,p:self.events.append((ch,p)))

    def test_complete_menu(self):
        families = [a for a in self.row.patch_menu.actions() if a.menu() is not None]
        self.assertEqual(len(families),16)
        self.assertEqual([a.data() for f in families for a in f.menu().actions()], list(range(128)))

    def test_editing_locked_by_default(self):
        self.assertTrue(self.row.name_lbl.isEnabled())
        self.assertIsNone(self.row.name_lbl.menu())
        self.assertEqual(
            self.row.name_lbl.focusPolicy(),
            Qt.FocusPolicy.NoFocus,
        )
        self.assertTrue(
            self.row.name_lbl.testAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents
            )
        )
        self.row._request_patch(71)
        self.assertEqual(self.events,[])

    def test_selection_request(self):
        self.panel.set_patch_editing_enabled(True)
        self.assertTrue(self.row.name_lbl.isEnabled())
        self.assertIs(self.row.name_lbl.menu(), self.row.patch_menu)
        self.assertFalse(
            self.row.name_lbl.testAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents
            )
        )
        self.row.patch_menu.actions()[8].menu().actions()[7].trigger()
        self.assertEqual(self.events,[(2,71)])
        self.assertEqual(self.row.name_lbl.text(),"Violin")

    def test_percussion_and_empty_disabled(self):
        self.panel.set_patch_editing_enabled(True)
        for ch in (0,9):
            row=self.panel._rows[ch]
            self.assertEqual(row.name_lbl.isEnabled(), ch == 9)
            self.assertIs(row.name_lbl.menu(), row.patch_menu if ch == 9 else None)
            row._request_patch(71)
        self.assertEqual(self.events,[])

    def test_explicit_assignment_request(self):
        events = []
        self.panel.soundfont_patch_requested.connect(events.append)
        self.row.assignment_action.trigger()
        self.assertEqual(events, [])
        self.panel.set_patch_editing_enabled(True)
        self.row.assignment_action.trigger()
        self.panel._rows[9].assignment_action.trigger()
        self.assertEqual(events, [2, 9])

    def test_mix_controls_preserved(self):
        self.panel.set_patch_editing_enabled(False)
        self.assertTrue(self.row.mute_btn.isEnabled())
        self.row.mute_btn.setChecked(True)
        self.panel.set_patch_editing_enabled(True)
        self.assertTrue(self.panel.mix_state()[1][2])

    def test_document_clear_disables_selection(self):
        self.panel.set_patch_editing_enabled(True)
        self.panel.set_document(None)
        self.assertFalse(self.row.name_lbl.isEnabled())
        self.row._request_patch(71)
        self.assertEqual(self.events,[])


    def test_playback_lock_and_restore(self):
        self.panel.set_patch_editing_enabled(True)
        action = self.row.patch_menu.actions()[8].menu().actions()[7]

        self.panel.set_patch_editing_enabled(False)
        self.assertTrue(self.row.name_lbl.isEnabled())
        self.assertIsNone(self.row.name_lbl.menu())
        self.assertEqual(self.row.name_lbl.text(), "Violin")
        action.trigger()
        self.assertEqual(self.events, [])

        self.panel.set_patch_editing_enabled(True)
        self.assertIs(self.row.name_lbl.menu(), self.row.patch_menu)
        action.trigger()
        self.assertEqual(self.events, [(2, 71)])
