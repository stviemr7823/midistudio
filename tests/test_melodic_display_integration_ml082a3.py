import unittest
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import QTimer
from midi_studio.ui.main_window import MainWindow
from midi_studio.ui.viewport_tabs import TabbedViewport3D
from midi_studio.engine.melodic_note_projection import NoteProjection
from midi_studio.engine.melodic_projection_background import ProjectionBackground

class DisplayIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_selector_and_dispatch(self):
        with patch("midi_studio.ui.viewport_tabs.PerformanceWindow") as perf:
            perf.return_value.workspace = Mock()
            tabs = TabbedViewport3D(QWidget())
            try:
                self.assertEqual(tabs.pitch_mode_combo.currentData(), "melodic_runs")
                tabs.set_view_mode("Melodic Analysis")
                self.assertIs(tabs.stack.currentWidget(), tabs.melodic_analysis_view)
                tabs.set_playhead(3.5, playing=True)
                self.assertEqual(tabs.melodic_analysis_view._playhead, 3.5)
                tabs.set_channel_mix([False]*16, [True]*16, [False]*16)
                self.assertEqual(tabs.melodic_analysis_view._visible, [False]*16)
                tabs.set_view_mode("Pitch")
                self.assertEqual(tabs.pitch_mode_combo.currentData(), "pitch_contour")
                tabs.set_view_mode("Melodic Runs")
                self.assertEqual(tabs.pitch_mode_combo.currentData(), "melodic_runs")
            finally:
                tabs.close()

    def test_worker_delivery_and_failure(self):
        owner = object()
        snapshot = SimpleNamespace(source_id="s", analysis_id="a")
        binding = Mock(document=owner, current=snapshot)
        binding.capture.return_value = SimpleNamespace(source_id="s", analysis_id="a")
        binding.is_current.return_value = True
        p = NoteProjection("s", "a", ())
        w = SimpleNamespace(_working_midi=owner, _melodic_binding=binding,
            active_doc=object(), log=Mock(), _require_gui_thread=Mock(),
            viewport_tabs=SimpleNamespace(melodic_analysis_view=Mock()))
        w._projection_timer = QTimer()
        w._projection_timer.setInterval(5)
        w._projection_timer.timeout.connect(lambda: MainWindow._poll_melodic_projection(w))
        for fail in (False, True):
            def loader(s):
                if fail: raise ValueError("test failure")
                return p
            w._projection_coordinator = ProjectionBackground(loader)
            try:
                w.viewport_tabs.melodic_analysis_view.reset_mock()
                MainWindow._request_melodic_projection(w)
                deadline = time.monotonic()+5
                while w._projection_timer.isActive() and time.monotonic()<deadline:
                    self.app.processEvents(); time.sleep(.005)
                self.assertFalse(w._projection_timer.isActive())
                if fail:
                    w.viewport_tabs.melodic_analysis_view.set_projection.assert_not_called()
                    w.viewport_tabs.melodic_analysis_view.clear_projection.assert_called()
                else:
                    w.viewport_tabs.melodic_analysis_view.set_projection.assert_called_once_with(
                        p, document=w.active_doc, source_id="s", analysis_id="a")
                self.assertIs(w._melodic_binding, binding)
            finally:
                MainWindow._clear_melodic_projection(w)
                w._projection_coordinator.close()
