import tempfile
import unittest

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import mido

from PySide6.QtWidgets import QApplication

from midi_studio.ui.event_map_view import (
    EventMapCanvas,
    EventMapView,
)

from midi_studio.ui.performance_window import (
    PerformanceWindow,
)


def create_specimen(path, program=40):

    mid = mido.MidiFile(
        type=0,
        ticks_per_beat=480,
    )

    track = mid.add_track()

    track.extend([
        mido.MetaMessage(
            "set_tempo", tempo=500000
        ),
        mido.MetaMessage(
            "time_signature",
            numerator=4,
            denominator=4,
        ),
        mido.Message(
            "program_change",
            program=program,
        ),
        mido.Message(
            "control_change",
            control=7,
            value=100,
        ),
        mido.Message(
            "control_change",
            control=11,
            value=80,
            time=480,
        ),
        mido.MetaMessage(
            "set_tempo",
            tempo=600000,
            time=1440,
        ),
        mido.MetaMessage(
            "end_of_track",
            time=1920,
        ),
    ])

    mid.save(str(path))


class EventMapViewTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.app = (
            QApplication.instance()
            or QApplication([])
        )

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.path = (
            Path(self.temp.name)
            / "working.mid"
        )

        create_specimen(self.path)

        self.document = SimpleNamespace(
            filepath=self.path
        )

        self.view = EventMapView()

        self.addCleanup(self.view.close)

    def load(self):

        self.view.invalidate_document(
            self.document
        )

        self.view.ensure_loaded()

        self.assertIsNotNone(
            self.view.canvas.event_map
        )

    def test_empty_view(self):

        self.assertIsNone(
            self.view.canvas.event_map
        )

    def test_lazy_generation(self):

        self.view.invalidate_document(
            self.document
        )

        self.assertFalse(
            self.view._loaded
        )

        self.load()

        self.assertTrue(
            self.view._loaded
        )

    def test_exact_source_events(self):

        self.load()

        event_map = (
            self.view.canvas.event_map
        )

        programs = [
            item.event.value("program")
            for item in event_map.events
            if item.family == "program"
        ]

        self.assertEqual(programs, [40])

    def test_revision_invalidation(self):

        self.load()

        create_specimen(
            self.path, program=73
        )

        self.view.invalidate_document(
            self.document
        )

        self.assertIsNone(
            self.view.canvas.event_map
        )

        self.view.ensure_loaded()

        programs = [
            item.event.value("program")
            for item in
                self.view.canvas.event_map.events
            if item.family == "program"
        ]

        self.assertEqual(programs, [73])

    def test_no_repeated_generation(self):

        self.load()

        before = self.view.canvas.event_map

        self.view.ensure_loaded()

        self.assertIs(
            before,
            self.view.canvas.event_map,
        )

    def test_cell_cache(self):

        self.load()

        canvas = self.view.canvas

        first = canvas.graphical_cells()
        second = canvas.graphical_cells()

        self.assertIs(first, second)

        canvas.resize(
            canvas.width() + 300,
            canvas.height(),
        )

        third = canvas.graphical_cells()

        self.assertIsNot(first, third)

    def test_timeline_geometry(self):

        self.load()

        canvas = self.view.canvas
        canvas.resize(900, 500)

        self.assertEqual(
            canvas.tick_x(0),
            canvas.LABEL_WIDTH,
        )

        self.assertGreater(
            canvas.tick_x(1920),
            canvas.tick_x(480),
        )

        self.assertAlmostEqual(
            canvas.tick_x(
                canvas.event_map.end_tick
            ),
            canvas.width()
            - canvas.RIGHT_MARGIN,
        )

    def test_default_fit(self):

        self.load()

        canvas = self.view.canvas

        self.assertEqual(canvas.zoom, 1)

        self.assertEqual(
            canvas.visible_interval(),
            (0, canvas.event_map.end_tick),
        )

    def test_zoom_reduces_visible_span(self):

        self.load()

        canvas = self.view.canvas

        original = canvas.visible_span()

        canvas.set_zoom(4)

        self.assertEqual(canvas.zoom, 4)

        self.assertLess(
            canvas.visible_span(), original
        )

    def test_zoom_preserves_anchor(self):

        self.load()

        canvas = self.view.canvas

        canvas.set_zoom(2, 0.5)

        center = (
            canvas.start_tick
            + canvas.visible_span() / 2
        )

        canvas.set_zoom(8, 0.5)

        new_center = (
            canvas.start_tick
            + canvas.visible_span() / 2
        )

        self.assertLessEqual(
            abs(center - new_center), 1
        )

    def test_zoom_limits(self):

        self.load()

        canvas = self.view.canvas

        canvas.set_zoom(10000)

        self.assertEqual(
            canvas.zoom,
            canvas.MAX_ZOOM,
        )

        canvas.set_zoom(0)

        self.assertEqual(canvas.zoom, 1)

    def test_scroll_bounds(self):

        self.load()

        canvas = self.view.canvas

        canvas.set_zoom(4)

        canvas.set_start_tick(1000000)

        self.assertEqual(
            canvas.start_tick,
            canvas.maximum_start(),
        )

        canvas.set_start_tick(-100)

        self.assertEqual(
            canvas.start_tick, 0
        )

    def test_scrollbar_navigation(self):

        self.load()

        canvas = self.view.canvas

        canvas.set_zoom(4)

        scrollbar = self.view.timeline_scroll

        self.assertTrue(
            scrollbar.isEnabled()
        )

        scrollbar.setValue(
            scrollbar.maximum()
        )

        self.assertEqual(
            canvas.start_tick,
            canvas.maximum_start(),
        )

    def test_fit_restores_document(self):

        self.load()

        canvas = self.view.canvas

        canvas.set_zoom(8)

        canvas.set_start_tick(200)

        canvas.fit_document()

        self.assertEqual(canvas.zoom, 1)

        self.assertEqual(
            canvas.start_tick, 0
        )

        self.assertFalse(
            self.view.timeline_scroll.isEnabled()
        )

    def test_visible_event_reconciliation(self):

        self.load()

        canvas = self.view.canvas

        canvas.set_zoom(4)

        start, end = canvas.visible_interval()

        expected = {
            item.identity
            for item in
            canvas.event_map.events_between(
                start, end
            )
        }

        actual = [
            item.identity
            for cell in canvas.graphical_cells()
            for item in cell.events
        ]

        self.assertEqual(
            set(actual), expected
        )

        self.assertEqual(
            len(actual), len(expected)
        )

    def test_navigation_invalidates_cache(self):

        self.load()

        canvas = self.view.canvas

        before = canvas.graphical_cells()

        canvas.set_zoom(4)

        after = canvas.graphical_cells()

        self.assertIsNot(before, after)

        self.assertIs(
            after,
            canvas.graphical_cells(),
        )

    def test_instrument_label(self):

        self.load()

        canvas = self.view.canvas

        labels = [
            canvas.lane_label(lane)
            for lane in canvas.event_map.lanes
        ]

        self.assertIn("1 · Violin", labels)

    def test_document_change_resets_navigation(self):

        self.load()

        canvas = self.view.canvas

        canvas.set_zoom(8)

        self.view.invalidate_document(
            self.document
        )

        self.view.ensure_loaded()

        self.assertEqual(canvas.zoom, 1)

        self.assertEqual(
            canvas.start_tick, 0
        )

    def test_magnified_render(self):

        self.load()

        canvas = self.view.canvas

        canvas.resize(900, 500)

        canvas.set_zoom(4)

        self.assertFalse(
            canvas.grab().isNull()
        )

    def test_cell_hit_preserves_identity(self):

        self.load()

        canvas = self.view.canvas
        canvas.resize(1000, 500)

        cell = next(
            item for item in canvas.graphical_cells()
            if item.family == "expression"
        )

        hits = canvas.events_at(
            canvas.cell_rect(cell).center()
        )

        self.assertTrue(
            all(
                event.identity in {
                    hit.identity for hit in hits
                }
                for event in cell.events
            )
        )

    def test_tempo_point_selection(self):

        from PySide6.QtCore import QPointF

        self.load()

        canvas = self.view.canvas
        canvas.resize(1000, 500)

        item = next(
            event for event in canvas.event_map.events
            if event.family == "tempo"
            and event.tick > 0
        )

        point = QPointF(
            canvas.tick_x(item.tick),
            canvas.tempo_ordinate(100),
        )

        hits = canvas.events_at(point)

        self.assertIn(
            item.identity,
            [hit.identity for hit in hits],
        )

    def test_tempo_segment_selection(self):

        from PySide6.QtCore import QPointF

        self.load()

        canvas = self.view.canvas
        canvas.resize(1000, 500)

        point = QPointF(
            canvas.tick_x(1000),
            canvas.tempo_ordinate(120),
        )

        hits = canvas.events_at(point)

        self.assertEqual(
            [item.identity for item in hits],
            [(0, 0)],
        )

    def test_filter_retains_exact_events(self):

        self.load()

        canvas = self.view.canvas

        canvas.set_filter("Dynamics")

        self.assertEqual(
            {
                cell.family
                for cell in canvas.graphical_cells()
            },
            {"volume", "expression"},
        )

    def test_filter_does_not_modify_projection(self):

        self.load()

        canvas = self.view.canvas

        before = canvas.event_map.events

        canvas.set_filter("Tempo")
        canvas.set_filter("All events")

        self.assertIs(
            before, canvas.event_map.events
        )

    def test_event_properties(self):

        self.load()

        canvas = self.view.canvas

        item = next(
            item for item in canvas.event_map.events
            if item.family == "expression"
        )

        text = canvas.event_properties(item)

        self.assertIn("Expression", text)
        self.assertIn("CC 11", text)
        self.assertIn("80", text)
        self.assertIn("Absolute tick: 480", text)
        self.assertIn("Channel: 1", text)

    def test_exact_selection(self):

        self.load()

        canvas = self.view.canvas

        item = canvas.event_map.event((0, 0))

        canvas.select_identity(item.identity)

        self.assertEqual(
            canvas.selected_identity,
            item.identity,
        )

        self.assertIn(
            "120.000000 BPM",
            self.view.event_properties.toPlainText(),
        )

    def test_selection_survives_navigation(self):

        self.load()

        canvas = self.view.canvas

        canvas.select_identity((0, 0))

        canvas.set_zoom(8)

        canvas.set_start_tick(
            canvas.maximum_start()
        )

        self.assertEqual(
            canvas.selected_identity,
            (0, 0),
        )

    def test_document_change_clears_selection(self):

        self.load()

        canvas = self.view.canvas

        canvas.select_identity((0, 0))

        self.view.invalidate_document(
            self.document
        )

        self.assertIsNone(
            canvas.selected_identity
        )

    def test_filter_clears_selection(self):

        self.load()

        canvas = self.view.canvas

        canvas.select_identity((0, 0))

        canvas.set_filter("Dynamics")

        self.assertIsNone(
            canvas.selected_identity
        )

    def test_collision_choice(self):

        self.load()

        canvas = self.view.canvas

        items = (
            canvas.event_map.event((0, 2)),
            canvas.event_map.event((0, 3)),
        )

        self.view._show_candidates(items)

        self.assertEqual(
            self.view.event_candidates.count(), 3
        )

        self.view.event_candidates.setCurrentIndex(2)

        self.assertEqual(
            canvas.selected_identity,
            (0, 3),
        )

    def test_label_column_not_selectable(self):

        from PySide6.QtCore import QPointF

        self.load()

        self.assertEqual(
            self.view.canvas.events_at(
                QPointF(30, 50)
            ),
            (),
        )

    def test_mouse_selects_exact_instruction(self):

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self.load()

        canvas = self.view.canvas
        canvas.resize(1000, 500)

        canvas.set_filter("Tempo")

        point = (
            canvas.tick_x(1000),
            canvas.tempo_ordinate(120),
        )

        from PySide6.QtCore import QPoint

        QTest.mouseClick(
            canvas,
            Qt.MouseButton.LeftButton,
            pos=QPoint(
                round(point[0]),
                round(point[1]),
            ),
        )

        self.assertEqual(
            canvas.selected_identity,
            (0, 0),
        )

        self.assertFalse(
            self.view.properties_panel.isHidden()
        )

    def test_selected_render(self):

        self.load()

        canvas = self.view.canvas

        canvas.resize(1000, 500)

        canvas.select_identity((0, 0))

        self.assertFalse(
            canvas.grab().isNull()
        )

    def test_render(self):

        self.load()

        canvas = self.view.canvas
        canvas.resize(900, 500)

        pixmap = canvas.grab()

        self.assertFalse(
            pixmap.isNull()
        )

    def test_error_is_contained(self):

        self.view.invalidate_document(
            SimpleNamespace(
                filepath=self.path.with_name(
                    "missing.mid"
                )
            )
        )

        self.view.ensure_loaded()

        self.assertIsNone(
            self.view.canvas.event_map
        )

        self.assertIn(
            "unavailable",
            self.view.canvas.message,
        )

    def test_document_clear(self):

        self.load()

        self.view.invalidate_document(None)

        self.assertIsNone(
            self.view.canvas.event_map
        )

        self.assertFalse(
            self.view._loaded
        )

    def test_window_tabs(self):

        window = PerformanceWindow()

        try:

            self.assertEqual(
                window.tabs.count(), 2
            )

            self.assertIs(
                window.tabs.widget(0),
                window.workspace,
            )

            self.assertIs(
                window.tabs.widget(1),
                window.event_map_view,
            )

            self.assertEqual(
                window.tabs.tabText(1),
                "Event Map",
            )

        finally:

            window.hide()
            window.deleteLater()

    def test_document_signal(self):

        window = PerformanceWindow()

        try:

            window.workspace.event_map_document_changed.emit(
                self.document
            )

            window.event_map_view.ensure_loaded()

            self.assertIsNotNone(
                window.event_map_view.canvas.event_map
            )

            window.workspace.set_document(None)

            self.assertIsNone(
                window.event_map_view.canvas.event_map
            )

        finally:

            window.hide()
            window.deleteLater()


if __name__ == "__main__":
    unittest.main()
