"""Vertical scrolling and independent staff geometry."""

from types import SimpleNamespace

import numpy as np
import pytest

from PySide6.QtWidgets import QApplication

from midi_studio.midi.models import NOTE_DTYPE, TempoPoint
from midi_studio.midi.measure_map import build_measure_map

from midi_studio.ui.viewport_performance import (
    PerformanceViewport,
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def view(app):
    widget = PerformanceViewport()
    widget.resize(1000, 600)
    widget.show()

    app.processEvents()

    yield widget

    widget.close()


def document(channels=16):
    notes = np.zeros(channels * 16, dtype=NOTE_DTYPE)

    for channel in range(channels):
        rows = notes[
            channel * 16:(channel + 1) * 16
        ]

        rows["channel"] = channel
        rows["pitch"] = (
            48 + channel + np.arange(16) % 5
        )
        rows["velocity"] = 80
        rows["start_tick"] = np.arange(16) * 480
        rows["duration_ticks"] = 360

    return SimpleNamespace(
        notes=notes,
        measure_map=build_measure_map(480, 30720),
        ticks_per_beat=480,
        tempo_map=[
            TempoPoint(0, 0.0, 120.0, 500000)
        ],
        channels={
            channel: SimpleNamespace(
                display_name=f"Instrument {channel + 1}"
            )
            for channel in range(channels)
        },
    )


def test_default_staff_height(view):
    view.set_document(document())

    assert view.canvas.staff_height == 64

    assert view.canvas.total_lane_height() == (
        16 * 64
    )


def test_scrollbar_range(view):
    view.set_document(document())

    expected = max(
        0,
        16 * 64
        - view.canvas.available_lane_height(),
    )

    assert view.vertical_scroll.maximum() == expected
    assert expected > 0


def test_scroll_preserves_horizontal_viewport(view):
    view.set_document(document())

    before = view.canvas.viewport

    view.vertical_scroll.setValue(128)

    assert view.canvas.vertical_offset == 128
    assert view.canvas.viewport == before


def test_bottom_staff_reachable(view):
    view.set_document(document())

    view.vertical_scroll.setValue(
        view.vertical_scroll.maximum()
    )

    lanes = view.canvas.lane_geometry()

    assert lanes[-1][0] == 15


def test_staff_height_slider(view):
    view.set_document(document())

    view.staff_height_slider.setValue(96)

    assert view.canvas.staff_height == 96
    assert view.canvas.total_lane_height() == (
        16 * 96
    )


def test_individual_staff_height(view):
    view.set_document(document())

    view.canvas.set_channel_height(0, 128)

    assert view.canvas.channel_height(0) == 128
    assert view.canvas.channel_height(1) == 64

    assert view.canvas.total_lane_height() == (
        15 * 64 + 128
    )


def test_staff_height_bounds(view):
    view.set_document(document())

    view.canvas.set_staff_height(1)
    assert view.canvas.staff_height == 36

    view.canvas.set_staff_height(1000)
    assert view.canvas.staff_height == 192


def test_visibility_updates_scroll_range(view):
    view.set_document(document())

    view.vertical_scroll.setValue(
        view.vertical_scroll.maximum()
    )

    visible = [False] * 16
    visible[0] = True

    view.set_channel_mix(
        visible,
        [False] * 16,
        [False] * 16,
    )

    assert view.vertical_scroll.maximum() == 0
    assert view.canvas.vertical_offset == 0


def test_single_staff_does_not_scroll(view):
    view.set_document(document(1))

    assert view.vertical_scroll.maximum() == 0
    assert not view.vertical_scroll.isEnabled()


def test_resize_updates_range(view, app):
    view.set_document(document())

    before = view.vertical_scroll.maximum()

    view.resize(1000, 750)
    app.processEvents()

    assert view.vertical_scroll.maximum() < before


def test_document_replacement_resets_offset(view):
    view.set_document(document())

    view.vertical_scroll.setValue(200)

    view.set_document(document(2))

    assert view.canvas.vertical_offset == 0


def test_canvas_offset_synchronizes_scrollbar(view):
    view.set_document(document())

    view.canvas.set_vertical_offset(150)

    assert view.vertical_scroll.value() == 150


def test_render_scrolled_workspace(view, app):
    doc = document()
    original = doc.notes.copy()

    view.set_document(doc)

    view.vertical_scroll.setValue(173)

    app.processEvents()

    assert not view.grab().isNull()

    np.testing.assert_array_equal(
        doc.notes, original
    )


def test_empty_document(view):
    view.set_document(None)

    assert view.canvas.total_lane_height() == 0
    assert view.vertical_scroll.maximum() == 0
