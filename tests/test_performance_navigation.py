"""Measure-based Performance workspace navigation."""

from types import SimpleNamespace

import numpy as np
import pytest

from PySide6.QtWidgets import QApplication

from midi_studio.midi.models import NOTE_DTYPE, TempoPoint
from midi_studio.midi.measure_map import build_measure_map

from midi_studio.ui.performance_geometry import (
    measure_viewport,
)

from midi_studio.ui.viewport_performance import (
    PerformanceViewport,
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def view(app):
    widget = PerformanceViewport()
    widget.resize(1100, 700)
    yield widget
    widget.close()


def document(bars=64):
    extent = bars * 1920

    notes = np.zeros(bars, dtype=NOTE_DTYPE)

    notes["channel"] = 0
    notes["pitch"] = 60
    notes["velocity"] = 80
    notes["start_tick"] = (
        np.arange(bars) * 1920
    )
    notes["duration_ticks"] = 480

    return SimpleNamespace(
        notes=notes,
        measure_map=build_measure_map(480, extent),
        ticks_per_beat=480,
        tempo_map=[
            TempoPoint(0, 0.0, 120.0, 500000)
        ],
        channels={
            0: SimpleNamespace(
                display_name="Violin"
            ),
        },
    )


def choose_count(view, count):
    view.measure_combo.setCurrentIndex(
        view.measure_combo.findData(count)
    )


def test_default_eight_measures(view):
    view.set_document(document())

    assert view.measure_combo.currentData() == 8

    bounds = view.canvas.viewport

    assert bounds.start == 0
    assert bounds.end == 8 * 1920
    assert view.horizontal_scroll.maximum() == 56


@pytest.mark.parametrize("count", [
    1, 2, 4, 8, 16, 32
])
def test_measure_count(view, count):
    view.set_document(document())

    choose_count(view, count)

    assert view.canvas.viewport.span == (
        count * 1920
    )


def test_scroll_to_measure(view):
    view.set_document(document())

    view.horizontal_scroll.setValue(24)

    bounds = view.canvas.viewport

    assert bounds.start == 24 * 1920
    assert bounds.end == 32 * 1920

    assert view.position_label.text() == (
        "Bars 25–32 / 64"
    )


def test_scroll_to_final_passage(view):
    view.set_document(document())

    view.horizontal_scroll.setValue(
        view.horizontal_scroll.maximum()
    )

    bounds = view.canvas.viewport

    assert bounds.start == 56 * 1920
    assert bounds.end == 64 * 1920


def test_fit_composition(view):
    view.set_document(document())

    view.fit_composition()

    assert view.measure_combo.currentData() == 0

    assert view.canvas.viewport.span == (
        64 * 1920
    )

    assert not view.horizontal_scroll.isEnabled()


def test_short_composition(view):
    view.set_document(document(3))

    assert view.canvas.viewport.span == 3 * 1920

    assert not view.horizontal_scroll.isEnabled()


def test_empty_document(view):
    view.set_document(None)

    assert view.canvas.viewport.span == 1
    assert not view.horizontal_scroll.isEnabled()


def test_mixed_meter():
    mm = build_measure_map(
        480, 3600, [
            (0, 3, 4),
            (1440, 6, 8),
        ]
    )

    first = measure_viewport(mm, 0, 1)
    second = measure_viewport(mm, 1, 1)
    last = measure_viewport(mm, 2, 1)

    assert first.start == 0
    assert first.end == 1440

    assert second.start == 1440
    assert second.end == 2880

    assert last.start == 2880
    assert last.end == 3600


def test_different_measure_lengths():
    mm = build_measure_map(
        480, 5760, [
            (0, 4, 4),
            (1920, 2, 4),
        ]
    )

    first = measure_viewport(mm, 0, 1)
    second = measure_viewport(mm, 1, 1)

    assert first.span == 1920
    assert second.span == 960


def test_custom_zoom_scroll(view):
    view.set_document(document())
    view.fit_composition()

    view.zoom_slider.setValue(20)

    assert view.measure_combo.currentData() == -1

    span = view.canvas.viewport.span

    view.horizontal_scroll.setValue(100000)

    assert view.canvas.viewport.span == pytest.approx(
        span
    )

    assert view.canvas.viewport.end == pytest.approx(
        view.canvas.viewport.total_ticks
    )


def test_navigation_does_not_modify_notes(view):
    doc = document()
    original = doc.notes.copy()

    view.set_document(doc)
    choose_count(view, 4)

    view.horizontal_scroll.setValue(20)
    view.fit_composition()

    np.testing.assert_array_equal(
        doc.notes, original
    )


def test_render_after_navigation(view, app):
    view.set_document(document())

    view.horizontal_scroll.setValue(12)

    view.show()
    app.processEvents()

    assert not view.grab().isNull()
