"""Deterministic musical snapping and UI integration."""

from fractions import Fraction
from types import SimpleNamespace

import numpy as np
import pytest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from midi_studio.midi.measure_map import build_measure_map
from midi_studio.midi.models import NOTE_DTYPE, TempoPoint

from midi_studio.ui.performance_selection import (
    SnapMode,
    select_measures,
    select_passage,
    snap_tick,
)

from midi_studio.ui.viewport_performance import (
    PerformanceViewport,
)


@pytest.fixture
def mm():
    return build_measure_map(480, 15360)


def test_measure_mode_unchanged(mm):
    assert select_passage(
        mm, 4000, 8500
    ) == select_measures(
        mm, 4000, 8500
    )


def test_beat_selection(mm):
    selection = select_passage(
        mm, 500, 1000, SnapMode.BEAT
    )

    assert selection.start_tick == 480
    assert selection.end_tick == 1440


@pytest.mark.parametrize(
    "divisor,expected",
    [(2, 240), (4, 120), (8, 60)],
)
def test_subdivisions(mm, divisor, expected):
    selection = select_passage(
        mm,
        10,
        15,
        SnapMode.SUBDIVISION,
        divisor,
    )

    assert selection.start_tick == 0
    assert selection.end_tick == expected


def test_free_tick_selection(mm):
    selection = select_passage(
        mm, 500.2, 700.8, SnapMode.FREE
    )

    assert selection.start_tick == 500
    assert selection.end_tick == 701


@pytest.mark.parametrize("mode", list(SnapMode))
def test_reverse_drag(mm, mode):
    assert select_passage(
        mm, 500, 2750, mode
    ) == select_passage(
        mm, 2750, 500, mode
    )


def test_cross_measure_beat_selection(mm):
    selection = select_passage(
        mm, 1500, 2000, SnapMode.BEAT
    )

    assert selection.start_tick == 1440
    assert selection.end_tick == 2400

    assert selection.first_measure == 1
    assert selection.last_measure == 2


def test_end_boundary_measure_label(mm):
    selection = select_passage(
        mm, 1500, 1700, SnapMode.BEAT
    )

    assert selection.end_tick == 1920
    assert selection.last_measure == 1


def test_exact_beat_boundary(mm):
    selection = select_passage(
        mm, 480, 480, SnapMode.BEAT
    )

    assert selection.start_tick == 480
    assert selection.end_tick == 960


def test_compound_meter():
    meter = build_measure_map(
        480, 2880, [(0, 6, 8)]
    )

    selection = select_passage(
        meter, 250, 260, SnapMode.BEAT
    )

    assert selection.start_tick == 240
    assert selection.end_tick == 480


def test_changing_meter():
    meter = build_measure_map(
        480,
        3600,
        [(0, 3, 4), (1440, 6, 8)],
    )

    selection = select_passage(
        meter,
        1300,
        1500,
        SnapMode.BEAT,
    )

    assert selection.start_tick == 960
    assert selection.end_tick == 1680


def test_fractional_subdivision():
    meter = build_measure_map(
        101, 300, [(0, 3, 8)]
    )

    selection = select_passage(
        meter,
        30,
        31,
        SnapMode.SUBDIVISION,
        2,
    )

    assert selection.start_tick == Fraction(101, 4)
    assert selection.end_tick == Fraction(101, 2)


def test_interrupted_measure():
    meter = build_measure_map(
        480, 2200, [(700, 3, 4)]
    )

    selection = select_passage(
        meter, 650, 680, SnapMode.BEAT
    )

    assert selection.start_tick == 480
    assert selection.end_tick == 700


@pytest.mark.parametrize("mode", list(SnapMode))
def test_terminal_endpoint(mode):
    meter = build_measure_map(480, 2200)

    selection = select_passage(
        meter, 2200, 2200, mode
    )

    assert selection.start_tick < 2200
    assert selection.end_tick == 2200


@pytest.mark.parametrize("mode", list(SnapMode))
def test_empty_document(mode):
    meter = build_measure_map(480, 0)

    assert select_passage(
        meter, 0, 0, mode
    ) is None


def test_nearest_snap_tick(mm):
    assert snap_tick(
        mm, 190, SnapMode.BEAT
    ) == 0

    assert snap_tick(
        mm, 300, SnapMode.BEAT
    ) == 480

    assert snap_tick(
        mm, 240, SnapMode.BEAT
    ) == 0


def test_free_nearest_tick(mm):
    assert snap_tick(
        mm, 500.8, SnapMode.FREE
    ) == 501


def test_invalid_subdivision(mm):
    with pytest.raises(ValueError):
        select_passage(
            mm,
            0,
            100,
            SnapMode.SUBDIVISION,
            3,
        )


@pytest.mark.parametrize(
    "value",
    [float("nan"), float("inf")],
)
def test_invalid_position(mm, value):
    with pytest.raises(ValueError):
        select_passage(
            mm, value, 0, SnapMode.BEAT
        )


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def view(app):
    widget = PerformanceViewport()

    notes = np.zeros(16, dtype=NOTE_DTYPE)

    notes["channel"] = 0
    notes["pitch"] = 60
    notes["velocity"] = 80
    notes["start_tick"] = np.arange(16) * 480
    notes["duration_ticks"] = 360

    document = SimpleNamespace(
        notes=notes,
        measure_map=build_measure_map(
            480, 15360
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

    widget.resize(1100, 650)
    widget.set_document(document)
    widget.show()

    app.processEvents()

    yield widget

    widget.close()


def choose_mode(view, mode):
    view.snap_combo.setCurrentIndex(
        view.snap_combo.findData(mode.value)
    )


def ruler_point(canvas, tick):
    left = min(
        180.0, canvas.width() * 0.30
    )

    width = canvas.width() - 8.0 - left

    return QPoint(
        round(
            left + canvas.viewport.tick_to_x(
                tick, width
            )
        ),
        99,
    )


def select_at(view, tick):
    QTest.mouseClick(
        view.canvas,
        Qt.MouseButton.LeftButton,
        pos=ruler_point(view.canvas, tick),
    )


def test_default_mode(view):
    assert view.canvas.snap_mode == SnapMode.MEASURE

    assert not view.subdivision_combo.isEnabled()


def test_beat_mode_ui(view):
    choose_mode(view, SnapMode.BEAT)

    select_at(view, 600)

    assert view.canvas.selection.start_tick == 480
    assert view.canvas.selection.end_tick == 960


def test_subdivision_mode_ui(view):
    choose_mode(view, SnapMode.SUBDIVISION)

    assert view.subdivision_combo.isEnabled()

    view.subdivision_combo.setCurrentIndex(
        view.subdivision_combo.findData(4)
    )

    select_at(view, 180)

    assert view.canvas.selection.start_tick == 120
    assert view.canvas.selection.end_tick == 240


def test_mode_change_preserves_selection(view):
    select_at(view, 2200)

    before = view.canvas.selection

    choose_mode(view, SnapMode.BEAT)

    assert view.canvas.selection == before


def test_subdivision_change_preserves_selection(view):
    choose_mode(view, SnapMode.SUBDIVISION)

    select_at(view, 180)

    before = view.canvas.selection

    view.subdivision_combo.setCurrentIndex(
        view.subdivision_combo.findData(8)
    )

    assert view.canvas.selection == before


def test_snap_mode_persists_during_navigation(view):
    choose_mode(view, SnapMode.BEAT)

    view.fit_composition()

    assert view.canvas.snap_mode == SnapMode.BEAT


def test_subdivision_control_disabled_in_free_mode(view):
    choose_mode(view, SnapMode.SUBDIVISION)

    assert view.subdivision_combo.isEnabled()

    choose_mode(view, SnapMode.FREE)

    assert not view.subdivision_combo.isEnabled()


def test_selection_remains_read_only(view):
    before = view.canvas._doc.notes.copy()

    choose_mode(view, SnapMode.SUBDIVISION)

    select_at(view, 600)

    np.testing.assert_array_equal(
        before, view.canvas._doc.notes
    )
