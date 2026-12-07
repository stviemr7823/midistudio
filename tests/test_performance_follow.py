"""Performance following and overview navigation."""

from types import SimpleNamespace

import numpy as np
import pytest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from midi_studio.midi.measure_map import build_measure_map
from midi_studio.midi.models import NOTE_DTYPE, TempoPoint

from midi_studio.ui.performance_geometry import TickViewport
from midi_studio.ui.viewport_performance import (
    PerformanceViewport,
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def view(app):
    widget = PerformanceViewport()

    bars = 64

    notes = np.zeros(bars, dtype=NOTE_DTYPE)

    notes["channel"] = 0
    notes["pitch"] = 60
    notes["velocity"] = 80
    notes["start_tick"] = (
        np.arange(bars) * 1920
    )
    notes["duration_ticks"] = 480

    doc = SimpleNamespace(
        notes=notes,
        measure_map=build_measure_map(
            480, bars * 1920
        ),
        ticks_per_beat=480,
        tempo_map=[
            TempoPoint(0, 0.0, 120.0, 500000)
        ],
        channels={
            0: SimpleNamespace(
                display_name="Violin",
                family="Strings",
            )
        },
    )

    widget.resize(1200, 750)
    widget.set_document(doc)
    widget.show()

    app.processEvents()

    yield widget

    widget.close()


def mode(view, name):
    view.tracking_combo.setCurrentIndex(
        view.tracking_combo.findData(name)
    )


def test_default_tracking(view):
    assert view.follow_playback_check.isChecked()

    assert view.tracking_combo.currentData() == (
        "centered"
    )


def test_centered_following(view):
    span = view.canvas.viewport.span

    view.set_playhead(40.0, playing=True)

    bounds = view.canvas.viewport
    tick = view.canvas._playhead_tick

    assert bounds.span == pytest.approx(span)

    assert (
        bounds.start + bounds.end
    ) / 2 == pytest.approx(tick)


def test_centered_beginning_clamp(view):
    view.set_playhead(0.5, playing=True)

    assert view.canvas.viewport.start == 0


def test_centered_ending_clamp(view):
    view.set_playhead(128.0, playing=True)

    assert view.canvas.viewport.end == (
        view.canvas.viewport.total_ticks
    )


def test_stationary_mode(view):
    mode(view, "stationary")

    before = view.canvas.viewport

    view.set_playhead(40.0, playing=True)

    assert view.canvas.viewport == before


def test_page_tracking(view):
    mode(view, "page")

    before = view.canvas.viewport

    view.set_playhead(2.0, playing=True)

    assert view.canvas.viewport == before

    view.set_playhead(20.0, playing=True)

    bounds = view.canvas.viewport

    assert bounds.start == before.end

    assert bounds.start <= (
        view.canvas._playhead_tick
    ) < bounds.end


def test_follow_disabled(view):
    view.follow_playback_check.setChecked(False)

    before = view.canvas.viewport

    view.set_playhead(40.0, playing=True)

    assert view.canvas.viewport == before


def test_paused_position_does_not_follow(view):
    before = view.canvas.viewport

    view.set_playhead(40.0, playing=False)

    assert view.canvas.viewport == before


def test_manual_scroll_suspends_following(view):
    view.horizontal_scroll.setValue(12)

    assert not view.follow_playback_check.isChecked()

    before = view.canvas.viewport

    view.set_playhead(40.0, playing=True)

    assert view.canvas.viewport == before


def test_reenable_following(view):
    view.horizontal_scroll.setValue(12)

    view.follow_playback_check.setChecked(True)

    view.set_playhead(60.0, playing=True)

    bounds = view.canvas.viewport

    assert (
        bounds.start + bounds.end
    ) / 2 == pytest.approx(
        view.canvas._playhead_tick
    )


def test_fit_composition_suspends_following(view):
    view.fit_composition()

    assert not view.follow_playback_check.isChecked()

    assert view.canvas.viewport.span == (
        view.canvas.viewport.total_ticks
    )


def test_measure_change_suspends_following(view):
    view.measure_combo.setCurrentIndex(
        view.measure_combo.findData(2)
    )

    assert not view.follow_playback_check.isChecked()


def test_overview_navigation_preserves_span(view):
    canvas = view.canvas
    rect = canvas.overview_rect()

    before = canvas.viewport

    point = QPoint(
        round(rect.left() + rect.width() * 0.5),
        round(rect.center().y()),
    )

    QTest.mouseClick(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=point,
    )

    after = canvas.viewport

    assert after.start > before.start

    assert after.span == pytest.approx(
        before.span
    )

    assert not view.follow_playback_check.isChecked()


def test_overview_drag_moves_viewport(view):
    canvas = view.canvas
    rect = canvas.overview_rect()

    before = canvas.viewport

    center = (
        (before.start + before.end) / 2
        / before.total_ticks
    )

    origin = QPoint(
        round(
            rect.left()
            + center * rect.width()
        ),
        round(rect.center().y()),
    )

    destination = QPoint(
        origin.x() + 100,
        origin.y(),
    )

    QTest.mousePress(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=origin,
    )

    QTest.mouseMove(canvas, destination)

    QTest.mouseRelease(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=destination,
    )

    assert canvas.viewport.start > before.start

    assert canvas.viewport.span == pytest.approx(
        before.span
    )


def test_overview_edge_resize(view):
    canvas = view.canvas
    rect = canvas.overview_rect()

    before = canvas.viewport

    right = (
        rect.left()
        + rect.width()
        * before.end
        / before.total_ticks
    )

    origin = QPoint(
        round(right),
        round(rect.center().y()),
    )

    destination = QPoint(
        origin.x() + 80,
        origin.y(),
    )

    QTest.mousePress(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=origin,
    )

    QTest.mouseMove(canvas, destination)

    QTest.mouseRelease(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=destination,
    )

    assert canvas.viewport.span > before.span


def test_overview_does_not_seek(view):
    before = view.canvas._playhead_tick

    rect = view.canvas.overview_rect()

    QTest.mouseClick(
        view.canvas,
        Qt.MouseButton.LeftButton,
        pos=QPoint(
            round(rect.center().x()),
            round(rect.center().y()),
        ),
    )

    assert view.canvas._playhead_tick == before


def test_pointer_centered_geometry():
    viewport = TickViewport(
        1000, 5000, 20000
    )

    anchor = 2000

    x = viewport.tick_to_x(anchor, 1000)

    zoomed = viewport.zoom(2.0, anchor)

    assert zoomed.span == 2000

    assert zoomed.tick_to_x(
        anchor, 1000
    ) == pytest.approx(x)


def test_selection_suspends_following(view):
    canvas = view.canvas

    left = min(
        180.0, canvas.width() * 0.30
    )

    QTest.mouseClick(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=QPoint(
            round(left + 100), 99
        ),
    )

    assert canvas.selection is not None

    assert not view.follow_playback_check.isChecked()


def test_following_preserves_instrument_selection(view):
    view.canvas.set_selected_channels((0,))

    view.set_playhead(40.0, playing=True)

    assert view.canvas.selected_channels == (0,)


def test_navigation_preserves_document(view):
    original = view.canvas._doc.notes.copy()

    view.set_playhead(40.0, playing=True)

    view.horizontal_scroll.setValue(100000)

    view.fit_composition()

    np.testing.assert_array_equal(
        original,
        view.canvas._doc.notes,
    )
