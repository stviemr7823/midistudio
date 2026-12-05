"""Playback presentation and signal preservation."""

import unittest

from PySide6.QtWidgets import QApplication, QWidget

from midi_studio.ui.transport_bar import TransportBar
from midi_studio.ui.viewport_tabs import TabbedViewport3D


class TransportPresentationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.bar = TransportBar()
        self.addCleanup(self.bar.close)

    def test_play_stop_button_alignment(self):
        self.assertEqual(
            self.bar.play_btn.width(),
            self.bar.stop_btn.width(),
        )

        width = self.bar.play_btn.width()
        self.bar.set_playing(True)

        self.assertEqual(self.bar.play_btn.text(), "Pause")
        self.assertEqual(self.bar.play_btn.width(), width)

    def test_position_and_indicator_widths(self):
        self.bar.set_duration(7260)
        self.bar.set_position(3661, 1234, 12)

        self.assertEqual(
            self.bar.time_lbl.text(),
            "61:01 / 121:00",
        )
        self.assertEqual(
            self.bar.bar_lbl.text(),
            "Bar 1234:12",
        )

        for label in (self.bar.time_lbl, self.bar.bar_lbl):
            self.assertGreaterEqual(
                label.minimumWidth(),
                label.fontMetrics().horizontalAdvance(
                    label.text()
                ),
            )

    def test_transport_signals(self):
        self.bar.set_enabled_state(True)
        received = []

        self.bar.play_pause_clicked.connect(
            lambda: received.append("play")
        )
        self.bar.stop_clicked.connect(
            lambda: received.append("stop")
        )

        self.bar.play_btn.click()
        self.bar.stop_btn.click()

        self.assertEqual(received, ["play", "stop"])

    def test_seek_and_gain_preserved(self):
        seeks = []
        gains = []

        self.bar.seek_requested.connect(seeks.append)
        self.bar.gain_changed.connect(gains.append)

        self.bar.set_duration(240)
        self.bar._on_press()
        self.bar.scrubber.setValue(250)
        self.bar._on_moved(250)
        self.bar._on_release()

        self.assertEqual(seeks, [60.0])

        self.bar.set_gain(0.31)
        self.assertEqual(gains, [])

        self.bar.gain_slider.setValue(75)

        self.assertEqual(gains, [0.75])
        self.assertEqual(
            self.bar.gain_lbl.text(), "Gain 0.75"
        )

    def test_camera_relocation_preserves_signal(self):
        tabs = TabbedViewport3D(QWidget())
        self.addCleanup(tabs.close)

        control = self.bar.cam_combo
        self.assertEqual(self.bar.layout().indexOf(control), -1)

        tabs.install_camera_control(control)

        self.assertIs(control.parentWidget(), tabs)
        self.assertGreaterEqual(
            tabs.header_layout.indexOf(control), 0
        )

        modes = []
        self.bar.camera_mode_changed.connect(modes.append)
        control.setCurrentText("Free Camera")

        self.assertEqual(modes, ["Free Camera"])
        self.assertEqual(tabs.tab_bar.count(), 2)
        self.assertEqual(tabs.stack.count(), 3)

    def test_contextual_viewport_modes(self):
        tabs = TabbedViewport3D(QWidget())
        self.addCleanup(tabs.close)

        camera = self.bar.cam_combo
        tabs.install_camera_control(camera)

        camera.setCurrentText("Free Camera")

        modes = []
        tabs.view_mode_changed.connect(modes.append)

        self.assertEqual(tabs.tab_bar.count(), 2)
        self.assertEqual(tabs.tab_bar.tabText(0), "Velocity")
        self.assertEqual(tabs.tab_bar.tabText(1), "Pitch")
        self.assertEqual(tabs.stack.count(), 3)

        self.assertEqual(tabs.stack.currentIndex(), 0)
        self.assertFalse(camera.isHidden())
        self.assertTrue(tabs.pitch_mode_combo.isHidden())

        tabs.tab_bar.setCurrentIndex(1)

        self.assertEqual(tabs.stack.currentIndex(), 1)
        self.assertTrue(camera.isHidden())
        self.assertFalse(tabs.pitch_mode_combo.isHidden())
        self.assertEqual(modes[-1], "pitch_contour")

        tabs.pitch_mode_combo.setCurrentIndex(1)

        self.assertEqual(tabs.stack.currentIndex(), 2)
        self.assertEqual(modes[-1], "melodic_runs")

        tabs.tab_bar.setCurrentIndex(0)

        self.assertEqual(tabs.stack.currentIndex(), 0)
        self.assertFalse(camera.isHidden())
        self.assertTrue(tabs.pitch_mode_combo.isHidden())
        self.assertEqual(camera.currentText(), "Free Camera")
        self.assertEqual(modes[-1], "velocity_bars")

        tabs.tab_bar.setCurrentIndex(1)

        self.assertEqual(tabs.stack.currentIndex(), 2)
        self.assertEqual(tabs.pitch_mode_combo.currentIndex(), 1)

        tabs.set_view_mode("pitch_contour")
        self.assertEqual(tabs.stack.currentIndex(), 1)

        tabs.set_view_mode("Melodic Runs")
        self.assertEqual(tabs.stack.currentIndex(), 2)

        tabs.set_view_mode("Velocity")
        self.assertEqual(tabs.stack.currentIndex(), 0)



if __name__ == "__main__":
    unittest.main()
