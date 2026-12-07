"""Musical passage selection qualification."""

from fractions import Fraction
from types import SimpleNamespace

import numpy as np
import pytest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from midi_studio.midi.models import NOTE_DTYPE, TempoPoint
from midi_studio.midi.measure_map import build_measure_map

from midi_studio.ui.performance_selection import (
    PassageSelection,
    select_measures,
)

from midi_studio.ui.viewport_performance import (
    PerformanceViewport,
)


def test_single_measure():
    mm = build_measure_map(480, 15360)

    selected = select_measures(mm, 2000, 2100)

    assert selected.start_tick == 1920
    assert selected.end_tick == 3840
    assert selected.label == "Bar 2"


def test_multiple_measures():
    mm = build_measure_map(480, 15360)

    selected = select_measures(mm, 4000, 8500)

    assert selected.start_tick == 3840
    assert selected.end_tick == 9600
    assert selected.label == "Bars 3–5"


def test_reverse_drag():
    mm = build_measure_map(480, 15360)

    assert (
        select_measures(mm, 4000, 8500)
        == select_measures(mm, 8500, 4000)
    )


def test_half_open_interval():
    selection = PassageSelection(
        Fraction(1920),
        Fraction(3840),
        2,
        2,
    )

    assert not selection.contains(1919)
    assert selection.contains(1920)
    assert selection.contains(3839)
    assert not selection.contains(3840)


def test_exact_measure_boundary():
    mm = build_measure_map(480, 15360)

    selection = select_measures(
        mm, 1920, 1920
    )

    assert selection.first_measure == 2
    assert selection.last_measure == 2


def test_mixed_meter():
    mm = build_measure_map(
        480, 3600, [
            (0, 3, 4),
            (1440, 6, 8),
        ]
    )

    selection = select_measures(
        mm, 100, 1600
    )

    assert selection.start_tick == 0
    assert selection.end_tick == 2880
    assert selection.label == "Bars 1–2"


def test_partial_final_measure():
    mm = build_measure_map(
        480, 2200
    )

    selection = select_measures(
        mm, 2000, 2200
    )

    assert selection.start_tick == 1920
    assert selection.end_tick == 2200


def test_fractional_measure_boundaries():
    mm = build_measure_map(
        101, 300, [(0, 3, 8)]
    )

    selection = select_measures(
        mm, 0, 100
    )

    assert selection.end_tick == Fraction(303, 2)


def test_out_of_range_coordinates():
    mm = build_measure_map(480, 15360)

    selection = select_measures(
        mm, -1000, 100000
    )

    assert selection.start_tick == 0
    assert selection.end_tick == 15360


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def view(app):
    widget = PerformanceViewport()

    widget.resize(1100, 650)
    widget.show()

    app.processEvents()

    yield widget

    widget.close()


def document():
    bars = 32

    notes = np.zeros(
        bars * 2,
        dtype=NOTE_DTYPE,
    )

    for channel in range(2):
        rows = notes[
            channel * bars:(channel + 1) * bars
        ]

        rows["channel"] = channel
        rows["pitch"] = 60 + channel * 7
        rows["velocity"] = 80
        rows["start_tick"] = (
            np.arange(bars) * 1920
        )
        rows["duration_ticks"] = 480

    return SimpleNamespace(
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
            ),
            1: SimpleNamespace(
                display_name="Cello",
                family="Strings",
            ),
        },
    )


def ruler_point(canvas, tick):
    left = min(
        180.0, canvas.width() * 0.30
    )

    width = canvas.width() - 8.0 - left

    x = left + canvas.viewport.tick_to_x(
        tick, width
    )

    return QPoint(round(x), 99)


def select_passage(view):
    canvas = view.canvas

    QTest.mousePress(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=ruler_point(canvas, 4000),
    )

    QTest.mouseMove(
        canvas,
        ruler_point(canvas, 8500),
    )

    QTest.mouseRelease(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=ruler_point(canvas, 8500),
    )


def test_ruler_drag(view, app):
    view.set_document(document())
    app.processEvents()

    select_passage(view)

    selection = view.canvas.selection

    assert selection.start_tick == 3840
    assert selection.end_tick == 9600

    assert view.selection_label.text() == (
        "Selection: Bars 3–5"
    )


def test_clear_selection(view):
    view.set_document(document())
    select_passage(view)

    view.clear_selection_button.click()

    assert view.canvas.selection is None

    assert not view.clear_selection_button.isEnabled()


def test_escape_clears_selection(view):
    view.set_document(document())
    select_passage(view)

    QTest.keyClick(
        view.canvas, Qt.Key.Key_Escape
    )

    assert view.canvas.selection is None


def test_escape_cancels_active_gesture(view):
    view.set_document(document())
    select_passage(view)

    previous = view.canvas.selection

    canvas = view.canvas

    point = ruler_point(canvas, 11000)

    QTest.mousePress(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=point,
    )

    QTest.keyClick(
        canvas, Qt.Key.Key_Escape
    )

    QTest.mouseRelease(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=point,
    )

    assert canvas.selection == previous


def test_selection_preserved_by_navigation(view):
    view.set_document(document())
    select_passage(view)

    previous = view.canvas.selection

    view.horizontal_scroll.setValue(12)

    view.measure_combo.setCurrentIndex(
        view.measure_combo.findData(4)
    )

    view.fit_composition()

    assert view.canvas.selection == previous


def test_selection_preserved_by_staff_filter(view):
    view.set_document(document())
    select_passage(view)

    previous = view.canvas.selection

    view.show_no_staves()
    view.show_all_staves()

    assert view.canvas.selection == previous


def test_document_replacement_clears_selection(view):
    view.set_document(document())
    select_passage(view)

    view.set_document(document())

    assert view.canvas.selection is None


def test_selection_does_not_change_playhead(view):
    view.set_document(document())

    view.set_playhead(0.5)

    before = view.canvas._playhead_tick

    select_passage(view)

    assert view.canvas._playhead_tick == before


def test_render_selection_without_mutation(view, app):
    doc = document()

    original = doc.notes.copy()

    view.set_document(doc)
    select_passage(view)

    app.processEvents()

    assert not view.grab().isNull()

    view.show_no_staves()

    app.processEvents()

    assert not view.grab().isNull()

    np.testing.assert_array_equal(
        doc.notes, original
    )


def test_note_area_does_not_select_passage(view):
    view.set_document(document())

    QTest.mouseClick(
        view.canvas,
        Qt.MouseButton.LeftButton,
        pos=QPoint(350, 150),
    )

    assert view.canvas.selection is None
