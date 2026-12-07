"""Explicit instrument editing selection qualification."""

from types import SimpleNamespace

import numpy as np
import pytest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from midi_studio.midi.measure_map import build_measure_map
from midi_studio.midi.models import NOTE_DTYPE, TempoPoint

from midi_studio.ui.viewport_performance import (
    PerformanceViewport,
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def document():
    notes = np.zeros(24, dtype=NOTE_DTYPE)

    channels = (0, 2, 4, 7, 10, 15)

    for i, channel in enumerate(channels):
        rows = notes[i * 4:(i + 1) * 4]

        rows["channel"] = channel
        rows["pitch"] = 60 + i
        rows["velocity"] = 80
        rows["start_tick"] = np.arange(4) * 480
        rows["duration_ticks"] = 360

    return SimpleNamespace(
        notes=notes,
        measure_map=build_measure_map(
            480, 30720
        ),
        ticks_per_beat=480,
        tempo_map=[
            TempoPoint(0, 0.0, 120.0, 500000)
        ],
        channels={
            channel: SimpleNamespace(
                display_name=f"Instrument {channel + 1}",
                family="Strings",
            )
            for channel in channels
        },
    )


@pytest.fixture
def view(app):
    widget = PerformanceViewport()

    widget.resize(1100, 800)
    widget.set_document(document())
    widget.show()

    app.processEvents()

    yield widget

    widget.close()


def click_staff(view, channel, modifiers=None):
    canvas = view.canvas

    if modifiers is None:
        modifiers = Qt.KeyboardModifier.NoModifier

    for ch, y, height in canvas.lane_geometry():
        if ch == channel:
            point = QPoint(
                40,
                round(y + height / 2),
            )

            QTest.mouseClick(
                canvas,
                Qt.MouseButton.LeftButton,
                modifiers,
                point,
            )
            return

    raise AssertionError("Staff is not visible")


def test_default_empty_selection(view):
    assert view.canvas.selected_channels == ()

    assert not (
        view.clear_instruments_button.isEnabled()
    )


def test_single_staff_click(view):
    click_staff(view, 0)

    assert view.canvas.selected_channels == (0,)

    click_staff(view, 4)

    assert view.canvas.selected_channels == (4,)


def test_control_toggle(view):
    click_staff(view, 0)

    click_staff(
        view, 4,
        Qt.KeyboardModifier.ControlModifier,
    )

    assert view.canvas.selected_channels == (
        0, 4
    )

    click_staff(
        view, 0,
        Qt.KeyboardModifier.ControlModifier,
    )

    assert view.canvas.selected_channels == (4,)


def test_shift_contiguous_range(view):
    click_staff(view, 2)

    click_staff(
        view, 7,
        Qt.KeyboardModifier.ShiftModifier,
    )

    assert view.canvas.selected_channels == (
        2, 4, 7
    )


def test_reverse_shift_range(view):
    click_staff(view, 7)

    click_staff(
        view, 2,
        Qt.KeyboardModifier.ShiftModifier,
    )

    assert view.canvas.selected_channels == (
        2, 4, 7
    )


def test_select_displayed(view):
    view.canvas.set_displayed_channels(
        (2, 7, 15)
    )

    view.select_displayed_button.click()

    assert view.canvas.selected_channels == (
        2, 7, 15
    )


def test_clear_instruments(view):
    view.select_displayed_button.click()

    view.clear_instruments_button.click()

    assert view.canvas.selected_channels == ()


def test_hidden_selection_explicitly_reported(view):
    view.canvas.set_selected_channels(
        (0, 2, 4)
    )

    view.canvas.set_displayed_channels(
        (0, 4)
    )

    assert view.canvas.selected_channels == (
        0, 2, 4
    )

    assert view.canvas.hidden_selected_channels == (
        2,
    )

    assert (
        "1 hidden"
        in view.instrument_selection_label.text()
    )


def test_show_none_preserves_targets(view):
    view.canvas.set_selected_channels(
        (0, 4)
    )

    view.show_no_staves()

    assert view.canvas.selected_channels == (
        0, 4
    )

    assert view.canvas.hidden_selected_channels == (
        0, 4
    )

    assert not (
        view.select_displayed_button.isEnabled()
    )


def test_unknown_channel_rejected(view):
    with pytest.raises(ValueError):
        view.canvas.set_selected_channels(
            (1,)
        )


def test_navigation_preserves_targets(view):
    view.canvas.set_selected_channels(
        (0, 7)
    )

    view.horizontal_scroll.setValue(3)

    view.staff_height_slider.setValue(128)

    view.vertical_scroll.setValue(100)

    assert view.canvas.selected_channels == (
        0, 7
    )


def test_document_replacement_clears_targets(view):
    view.select_displayed_button.click()

    view.set_document(document())

    assert view.canvas.selected_channels == ()


def test_passage_and_instruments_independent(view):
    canvas = view.canvas

    left = min(
        180.0, canvas.width() * 0.30
    )

    QTest.mouseClick(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=QPoint(round(left + 100), 99),
    )

    before = canvas.selection

    assert before is not None

    click_staff(view, 0)

    assert canvas.selection == before

    view.clear_selection_button.click()

    assert canvas.selection is None
    assert canvas.selected_channels == (0,)


def test_playback_mix_independent(view):
    visible = [True] * 16
    muted = [False] * 16
    solo = [False] * 16

    muted[0] = True
    solo[4] = True

    view.set_channel_mix(
        visible, muted, solo
    )

    view.canvas.set_selected_channels(
        (0, 7)
    )

    assert muted[0]
    assert solo[4]

    assert view.canvas.selected_channels == (
        0, 7
    )


def test_render_without_midi_mutation(view, app):
    original = view.canvas._doc.notes.copy()

    view.canvas.set_selected_channels(
        (0, 2, 4)
    )

    app.processEvents()

    assert not view.grab().isNull()

    np.testing.assert_array_equal(
        original,
        view.canvas._doc.notes,
    )
