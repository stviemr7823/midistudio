"""Revision refresh and silent paused-position restoration."""

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from PySide6.QtWidgets import QApplication

from midi_studio.midi.measure_map import build_measure_map

from midi_studio.midi.models import (
    NOTE_DTYPE,
    TempoPoint,
)

from midi_studio.ui.performance_selection import (
    SnapMode,
    select_passage,
)

from midi_studio.ui.viewport_performance import (
    PerformanceViewport,
)

from midi_studio.playback.live_player import (
    LiveFluidPlayer,
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def document(
    channels=(0, 2, 4, 7, 10, 15),
    bars=64,
    bpm=120,
):
    notes = np.zeros(
        len(channels) * bars,
        dtype=NOTE_DTYPE,
    )

    for index, channel in enumerate(channels):
        rows = notes[
            index * bars:(index + 1) * bars
        ]

        rows["channel"] = channel
        rows["pitch"] = 60 + index
        rows["velocity"] = 80

        rows["start_tick"] = (
            np.arange(bars) * 1920
        )

        rows["duration_ticks"] = 480

    return SimpleNamespace(
        notes=notes,
        measure_map=build_measure_map(
            480,
            bars * 1920,
        ),
        ticks_per_beat=480,
        tempo_map=[
            TempoPoint(
                0,
                0.0,
                float(bpm),
                round(60000000 / bpm),
            )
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

    widget.resize(1100, 550)

    widget.set_document(document())
    widget.show()

    app.processEvents()

    yield widget

    widget.close()


def choose_passage(view):
    canvas = view.canvas

    selection = select_passage(
        canvas._doc.measure_map,
        4000,
        8500,
    )

    canvas._set_selection(selection)

    return selection


def test_preserve_passage(view):
    before = choose_passage(view)

    view.refresh_document(document())

    assert view.canvas.selection == before

    assert view.clear_selection_button.isEnabled()


def test_preserve_selected_channels(view):
    view.canvas.set_selected_channels(
        (0, 4, 15)
    )

    view.refresh_document(document())

    assert view.canvas.selected_channels == (
        0, 4, 15
    )


def test_preserve_hidden_targets(view):
    canvas = view.canvas

    canvas.set_selected_channels(
        (0, 2, 4)
    )

    canvas.set_displayed_channels(
        (0, 4)
    )

    view.refresh_document(document())

    assert canvas.selected_channels == (
        0, 2, 4
    )

    assert canvas.active_channels == (
        0, 4
    )

    assert canvas.hidden_selected_channels == (
        2,
    )

    assert (
        "1 hidden"
        in view.instrument_selection_label.text()
    )


def test_preserve_empty_staff_display(view):
    view.show_no_staves()

    view.refresh_document(document())

    assert view.canvas.active_channels == ()


def test_preserve_measure_navigation(view):
    view.measure_combo.setCurrentIndex(
        view.measure_combo.findData(4)
    )

    view.horizontal_scroll.setValue(12)

    before = view.canvas.viewport

    view.refresh_document(document())

    assert view.canvas.viewport == before

    assert view.measure_combo.currentData() == 4


def test_preserve_custom_magnification(view):
    view.zoom_slider.setValue(36)

    before = view.canvas.viewport

    view.refresh_document(document())

    assert view.canvas.viewport == before

    assert view.measure_combo.currentData() == -1


def test_preserve_fit(view):
    view.fit_composition()

    view.refresh_document(document())

    assert view.measure_combo.currentData() == 0

    assert view.canvas.viewport.span == (
        view.canvas.viewport.total_ticks
    )


def test_preserve_staff_heights(view):
    canvas = view.canvas

    canvas.set_staff_height(110)
    canvas.set_channel_height(4, 170)

    view.refresh_document(document())

    assert canvas.staff_height == 110

    assert canvas._staff_heights[4] == 170


def test_preserve_vertical_scroll(view, app):
    canvas = view.canvas

    canvas.set_staff_height(150)

    app.processEvents()

    canvas.set_vertical_offset(100)

    before = canvas.vertical_offset

    assert before > 0

    view.refresh_document(document())

    assert canvas.vertical_offset == before


def test_preserve_snapping(view):
    view.snap_combo.setCurrentIndex(
        view.snap_combo.findData(
            SnapMode.SUBDIVISION.value
        )
    )

    view.subdivision_combo.setCurrentIndex(
        view.subdivision_combo.findData(4)
    )

    view.refresh_document(document())

    assert view.canvas.snap_mode == (
        SnapMode.SUBDIVISION
    )

    assert view.canvas.subdivision == 4


def test_preserve_tracking_settings(view):
    view.tracking_combo.setCurrentIndex(
        view.tracking_combo.findData(
            "stationary"
        )
    )

    view.follow_playback_check.setChecked(
        False
    )

    view.refresh_document(document())

    assert not (
        view.follow_playback_check.isChecked()
    )

    assert view.tracking_combo.currentData() == (
        "stationary"
    )


def test_tempo_change_preserves_musical_selection(view):
    before = choose_passage(view)

    view.horizontal_scroll.setValue(10)

    viewport = view.canvas.viewport

    view.refresh_document(
        document(bpm=60)
    )

    assert view.canvas.selection == before

    assert view.canvas.viewport == viewport


def test_removed_channels_not_retained(view):
    canvas = view.canvas

    canvas.set_selected_channels(
        (0, 4, 15)
    )

    canvas.set_displayed_channels(
        (0, 4)
    )

    view.refresh_document(
        document(channels=(0, 2))
    )

    assert canvas.selected_channels == (
        0,
    )

    assert canvas.active_channels == (
        0,
    )


def test_changed_extent_invalidates_passage(view):
    choose_passage(view)

    view.refresh_document(
        document(bars=1)
    )

    assert view.canvas.selection is None

    assert (
        view.canvas.viewport.end
        <= view.canvas.viewport.total_ticks
    )


def test_new_document_clears_old_selection(view):
    choose_passage(view)

    view.canvas.set_selected_channels(
        (0, 4)
    )

    view.set_document(document())

    assert view.canvas.selection is None

    assert view.canvas.selected_channels == ()


def test_refresh_does_not_retain_active_gesture(view):
    previous = choose_passage(view)

    canvas = view.canvas

    canvas._selection_before_drag = previous
    canvas._selection_anchor = 12000

    canvas._set_selection(
        select_passage(
            canvas._doc.measure_map,
            12000,
            16000,
        )
    )

    view.refresh_document(document())

    assert canvas._selection_anchor is None

    assert canvas.selection == previous


def test_refresh_is_read_only(view):
    candidate = document()

    original = candidate.notes.copy()

    view.refresh_document(candidate)

    np.testing.assert_array_equal(
        candidate.notes,
        original,
    )


def player_state():
    return SimpleNamespace(
        _lib=Mock(),
        _player=object(),
        _midi_path="working.mid",
        _is_playing=False,
        _is_paused=False,
        _retained_tick=0,
    )


def test_restore_paused_position():
    state = player_state()

    assert LiveFluidPlayer.restore_paused_position(
        state, 3840
    )

    assert state._is_paused
    assert not state._is_playing
    assert state._retained_tick == 3840

    # No native playback call was made.
    assert state._lib.mock_calls == []


def test_paused_restore_rejects_playing_state():
    state = player_state()

    state._is_playing = True

    assert not LiveFluidPlayer.restore_paused_position(
        state, 3840
    )

    assert not state._is_paused
    assert state._retained_tick == 0


@pytest.mark.parametrize(
    "missing",
    ["_lib", "_player", "_midi_path"],
)
def test_paused_restore_requires_loaded_player(missing):
    state = player_state()

    setattr(state, missing, None)

    assert not LiveFluidPlayer.restore_paused_position(
        state, 3840
    )

    assert not state._is_paused
    assert state._retained_tick == 0
