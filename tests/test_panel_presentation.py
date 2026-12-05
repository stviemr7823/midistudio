"""Presentation-only witnesses for score and channel panels."""

import unittest
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication

from midi_studio.ui.analysis_panel import (
    ScoreOverviewWidget,
    _format_duration,
)
from midi_studio.ui.channel_panel import ChannelPanel
from midi_studio.ui.transport_bar import _fmt_time


class PanelPresentationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_duration_matches_transport(self):
        for seconds in (0, 0.9, 59.9, 60, 125.8, 3600.9):
            self.assertEqual(
                _format_duration(seconds),
                _fmt_time(seconds),
            )

    def test_all_distinct_meters_are_displayed(self):
        panel = ScoreOverviewWidget()
        self.addCleanup(panel.close)

        doc = SimpleNamespace(
            filepath=Path("sample.mid"),
            key_signatures=[],
            time_signatures=[
                SimpleNamespace(signature=s)
                for s in ("4/4", "3/4", "2/2", "4/4")
            ],
            tempo_map=[],
            duration_bars=100,
            duration_seconds=125.8,
            note_density=24.0,
        )

        panel.set_document(doc)
        self.assertEqual(panel.meter_val.text(), "4/4, 3/4, 2/2")
        self.assertEqual(panel.dur_val.text(), "02:05")

    def test_all_channel_numbers_fit(self):
        panel = ChannelPanel()
        self.addCleanup(panel.close)

        for index, row in enumerate(panel._rows):
            self.assertEqual(
                row.ch_lbl.text(),
                f"{index + 1:02d}",
            )
            self.assertGreaterEqual(
                row.ch_lbl.minimumWidth(),
                row.ch_lbl.sizeHint().width(),
            )

    def test_channel_description_and_controls(self):
        panel = ChannelPanel()
        self.addCleanup(panel.close)

        row = panel._rows[0]
        summary = SimpleNamespace(
            pitch_min=55,
            pitch_max=88,
            note_count=1245,
            patch_missing=False,
            display_name="Concert Violin",
            gm_name="Violin",
            bank=0,
            program=40,
            family="Strings",
        )

        row.set_summary(summary)

        self.assertEqual(row.name_lbl.text(), "Concert Violin")
        self.assertIn("1,245 notes", row.name_lbl.toolTip())
        from PySide6.QtWidgets import QPushButton

        self.assertIsInstance(row.name_lbl, QPushButton)
        self.assertIsNotNone(row.patch_menu)
        self.assertIsNone(row.name_lbl.menu())
        self.assertTrue(row.name_lbl.isEnabled())
        self.assertTrue(row.isEnabled())

        row.mute_btn.setChecked(True)
        row.solo_btn.setChecked(True)
        row.vis_btn.setChecked(False)

        visible, muted, solo = panel.mix_state()
        self.assertFalse(visible[0])
        self.assertTrue(muted[0])
        self.assertTrue(solo[0])

        row.set_summary(None)
        self.assertEqual(row.name_lbl.text(), "—")
        self.assertFalse(row.isEnabled())


    def test_mixer_signal_delivery(self):
        panel = ChannelPanel()
        self.addCleanup(panel.close)

        received = []
        panel.mix_state_changed.connect(
            lambda visible, muted, solo:
                received.append((visible, muted, solo))
        )

        row = panel._rows[0]

        row.vis_btn.setChecked(False)
        self.assertEqual(len(received), 1)
        self.assertFalse(received[-1][0][0])

        row.mute_btn.setChecked(True)
        self.assertEqual(len(received), 2)
        self.assertTrue(received[-1][1][0])

        row.solo_btn.setChecked(True)
        self.assertEqual(len(received), 3)
        self.assertTrue(received[-1][2][0])

        self.assertEqual(received[-1], panel.mix_state())

        # Reset must emit one consolidated notification.
        received.clear()
        panel.reset_toggles()

        self.assertEqual(len(received), 1)
        self.assertEqual(
            received[0],
            ([True] * 16, [False] * 16, [False] * 16),
        )


    def test_only_occupied_channels_are_visible(self):
        panel = ChannelPanel()
        self.addCleanup(panel.close)

        summary = SimpleNamespace(
            pitch_min=48,
            pitch_max=72,
            note_count=100,
            patch_missing=False,
            display_name="Warm Strings",
            gm_name="String Ensemble 1",
            bank=0,
            program=48,
            family="Strings",
        )

        panel.set_document(
            SimpleNamespace(channels={0: summary, 7: summary})
        )

        shown = [
            index for index, row in enumerate(panel._rows)
            if not row.isHidden()
        ]

        self.assertEqual(shown, [0, 7])
        self.assertEqual(len(panel.mix_state()[0]), 16)
        self.assertEqual(panel._rows[7].ch_lbl.text(), "08")

        panel.set_document(None)
        self.assertTrue(
            all(row.isHidden() for row in panel._rows)
        )


if __name__ == "__main__":
    unittest.main()
