"""Read-only permanent tempo lane qualification."""

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from midi_studio.midi.measure_map import (
    build_measure_map,
)

from midi_studio.midi.models import (
    NOTE_DTYPE,
    TempoPoint,
)

from midi_studio.ui.tempo_geometry import (
    TempoCurve,
    TempoSample,
)

from midi_studio.ui.viewport_performance import (
    PerformanceViewport,
)


def point(tick, bpm):
    return TempoPoint(
        tick,
        0.0,
        float(bpm),
        round(60000000 / bpm),
    )


@pytest.fixture
def curve():
    return TempoCurve([
        point(0, 120),
        point(1920, 100),
        point(3840, 150),
    ])


def test_default_tempo():
    curve = TempoCurve(())

    assert curve.bpm_at(1000) == 120


def test_prevailing_tempo(curve):
    assert curve.bpm_at(1919) == 120

    assert curve.bpm_at(1920) == 100

    assert curve.bpm_at(3839) == 100

    assert curve.bpm_at(3840) == 150


def test_same_tick_last_event_prevails():
    curve = TempoCurve([
        point(0, 120),
        point(480, 90),
        point(480, 80),
    ])

    assert curve.bpm_at(480) == 80


def test_step_geometry(curve):
    assert curve.stepped_points(
        960, 2880
    ) == (
        TempoSample(960, 120),
        TempoSample(1920, 120),
        TempoSample(1920, 100),
        TempoSample(2880, 100),
    )


def test_previous_tempo_visible_at_left_edge(curve):
    assert curve.stepped_points(
        2000, 3000
    ) == (
        TempoSample(2000, 100),
        TempoSample(3000, 100),
    )


def test_multiple_tempo_changes(curve):
    points = curve.stepped_points(
        0, 4800
    )

    assert len(points) == 6

    assert points[-1] == (
        TempoSample(4800, 150)
    )


def test_exact_right_boundary(curve):
    points = curve.stepped_points(
        0, 1920
    )

    assert points[-1] == (
        TempoSample(1920, 100)
    )


def test_empty_interval(curve):
    assert curve.stepped_points(
        1000, 1000
    ) == ()


def test_default_bpm_range(curve):
    assert curve.minimum == 20

    assert curve.maximum == 240


def test_source_range_not_clipped():
    curve = TempoCurve([
        point(0, 10),
        point(480, 600),
    ])

    assert curve.minimum == 10

    assert curve.maximum == 600


@pytest.mark.parametrize(
    "bpm", [20, 80, 120, 200, 240]
)
def test_bpm_geometry_round_trip(curve, bpm):
    y = curve.bpm_to_y(
        bpm, 120, 84
    )

    restored = curve.y_to_bpm(
        y, 120, 84
    )

    assert restored == pytest.approx(bpm)


def test_vertical_range_clamping(curve):
    assert curve.y_to_bpm(
        -100, 120, 84
    ) == 240

    assert curve.y_to_bpm(
        1000, 120, 84
    ) == 20


def test_redundant_events_do_not_add_steps():
    curve = TempoCurve([
        point(0, 120),
        point(480, 120),
        point(960, 120),
    ])

    assert curve.stepped_points(
        0, 1920
    ) == (
        TempoSample(0, 120),
        TempoSample(1920, 120),
    )


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def document(bpm=120, channels=6):
    bars = 32

    notes = np.zeros(
        bars * channels,
        dtype=NOTE_DTYPE,
    )

    for channel in range(channels):
        rows = notes[
            channel * bars:(channel + 1) * bars
        ]

        rows["channel"] = channel
        rows["pitch"] = 60 + channel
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
            point(0, bpm),
            point(1920, 100),
            point(3840, 150),
        ],
        channels={
            channel: SimpleNamespace(
                display_name=(
                    f"Instrument {channel + 1}"
                ),
                family="Strings",
            )
            for channel in range(channels)
        },
    )


@pytest.fixture
def view(app):
    widget = PerformanceViewport()

    widget.resize(1200, 750)
    widget.set_document(document())

    widget.show()

    app.processEvents()

    yield widget

    widget.close()


def test_tempo_lane_precedes_staves(view):
    canvas = view.canvas

    rect = canvas.tempo_rect()

    assert rect.top() >= canvas.RULER_BOTTOM

    assert rect.bottom() < canvas.LANES_TOP

    assert canvas.lane_geometry()[0][1] == (
        canvas.LANES_TOP
    )


def test_tempo_lane_stationary_when_scrolling(
    view, app
):
    canvas = view.canvas

    before = canvas.tempo_rect()

    canvas.set_staff_height(150)

    app.processEvents()

    canvas.set_vertical_offset(100)

    assert canvas.vertical_offset > 0

    assert canvas.tempo_rect() == before


def test_tempo_horizontal_alignment(view):
    canvas = view.canvas

    rect = canvas.tempo_rect()

    tick = 2200

    x = rect.left() + (
        canvas.viewport.tick_to_x(
            tick,
            rect.width(),
        )
    )

    actual, bpm = canvas.tempo_at(x)

    assert actual == pytest.approx(tick)

    assert bpm == 100


def test_ruler_selection_remains_available(view):
    canvas = view.canvas

    rect = canvas.tempo_rect()

    QTest.mouseClick(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=QPoint(
            round(rect.left() + 100),
            99,
        ),
    )

    assert canvas.selection is not None


def test_tempo_click_does_not_select_passage(view):
    canvas = view.canvas
    rect = canvas.tempo_rect()

    QTest.mouseClick(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=rect.center().toPoint(),
    )

    assert canvas.selection is None

    assert canvas.selected_channels == ()


def test_tempo_curve_rebuilt_after_revision(view):
    view.refresh_document(
        document(bpm=80)
    )

    assert (
        view.canvas._tempo_curve.bpm_at(0)
        == 80
    )


def test_tempo_curve_not_rebuilt_on_scroll(view):
    curve = view.canvas._tempo_curve

    view.horizontal_scroll.setValue(10)

    view.fit_composition()

    assert view.canvas._tempo_curve is curve


def test_tempo_lane_rendered_without_staves(view):
    canvas = view.canvas

    view.show_no_staves()

    assert canvas.active_channels == ()

    original = canvas._paint_tempo_lane

    witness = Mock(wraps=original)

    canvas._paint_tempo_lane = witness

    assert not canvas.grab().isNull()

    witness.assert_called()


def test_tempo_only_document(app):
    view = PerformanceViewport()

    view.resize(1100, 700)

    view.set_document(
        document(channels=0)
    )

    view.show()

    app.processEvents()

    canvas = view.canvas

    assert canvas.available_channels == ()

    witness = Mock(
        wraps=canvas._paint_tempo_lane
    )

    canvas._paint_tempo_lane = witness

    assert not canvas.grab().isNull()

    witness.assert_called()

    view.close()


def test_tempo_rendering_is_read_only(view):
    canvas = view.canvas

    original = canvas._doc.notes.copy()

    original_tempos = [
        (p.tick, p.bpm, p.tempo_us)
        for p in canvas._doc.tempo_map
    ]

    assert not canvas.grab().isNull()

    np.testing.assert_array_equal(
        canvas._doc.notes,
        original,
    )

    assert [
        (p.tick, p.bpm, p.tempo_us)
        for p in canvas._doc.tempo_map
    ] == original_tempos
