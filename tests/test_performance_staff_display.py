"""Independent staff display qualification."""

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
    widget.resize(1100, 700)
    widget.show()

    app.processEvents()

    yield widget

    widget.close()


def document():
    instruments = {
        0: ("Piccolo", "Pipe"),
        1: ("Oboe", "Reed"),
        2: ("Clarinet", "Reed"),
        3: ("French Horn", "Brass"),
        4: ("Trumpet", "Brass"),
        5: ("Violin", "Strings"),
        6: ("Cello", "Strings"),
        9: ("Standard", "Other"),
    }

    notes = np.zeros(
        len(instruments) * 8,
        dtype=NOTE_DTYPE,
    )

    for i, channel in enumerate(instruments):
        rows = notes[i * 8:(i + 1) * 8]

        rows["channel"] = channel
        rows["pitch"] = (
            48 + channel + np.arange(8) % 5
        )
        rows["velocity"] = 80
        rows["start_tick"] = np.arange(8) * 480
        rows["duration_ticks"] = 360

    return SimpleNamespace(
        notes=notes,
        measure_map=build_measure_map(480, 30720),
        ticks_per_beat=480,
        tempo_map=[
            TempoPoint(0, 0.0, 120.0, 500000)
        ],
        channels={
            ch: SimpleNamespace(
                display_name=name,
                family=family,
            )
            for ch, (name, family)
            in instruments.items()
        },
    )


def test_panel_collapsed_initially(view):
    assert view.staff_panel.isHidden()

    view.staves_button.setChecked(True)

    assert not view.staff_panel.isHidden()

    view.staves_button.setChecked(False)

    assert view.staff_panel.isHidden()


def test_active_instrument_checkboxes(view):
    view.set_document(document())

    assert set(view._staff_checks) == {
        0, 1, 2, 3, 4, 5, 6, 9
    }

    assert all(
        check.isChecked()
        for check in view._staff_checks.values()
    )


def test_individual_staff_display(view):
    view.set_document(document())

    view._staff_checks[1].setChecked(False)

    assert 1 not in view.canvas.active_channels
    assert 0 in view.canvas.active_channels

    view._staff_checks[1].setChecked(True)

    assert 1 in view.canvas.active_channels


def test_show_all_and_none(view):
    view.set_document(document())

    view.show_no_staves()

    assert view.canvas.active_channels == ()
    assert view.vertical_scroll.maximum() == 0

    view.show_all_staves()

    assert (
        view.canvas.active_channels
        == view.canvas.available_channels
    )


@pytest.mark.parametrize(
    "family,expected",
    [
        ("Woodwinds", (0, 1, 2)),
        ("Brass", (3, 4)),
        ("Strings", (5, 6)),
        ("Percussion", (9,)),
    ],
)
def test_instrument_family(view, family, expected):
    view.set_document(document())

    index = view.family_combo.findData(family)

    assert index >= 0

    view.family_combo.setCurrentIndex(index)

    assert view.canvas.active_channels == expected


def test_display_independent_of_main_visibility(view):
    view.set_document(document())

    view.show_no_staves()
    view._staff_checks[5].setChecked(True)

    view.set_channel_mix(
        [True] * 16,
        [False] * 16,
        [False] * 16,
    )

    assert view.canvas.active_channels == (5,)


def test_display_does_not_modify_main_flags(view):
    view.set_document(document())

    visible = [True] * 16
    muted = [False] * 16
    solo = [False] * 16

    before = (
        visible.copy(),
        muted.copy(),
        solo.copy(),
    )

    view.set_channel_mix(visible, muted, solo)

    view.show_no_staves()

    assert (visible, muted, solo) == before


def test_follow_main_visibility(view):
    view.set_document(document())

    visible = [False] * 16
    visible[3] = True

    view.set_channel_mix(
        visible,
        [False] * 16,
        [False] * 16,
    )

    view.show_all_staves()

    assert len(view.canvas.active_channels) == 8

    view._follow_main_visibility()

    assert view.canvas.active_channels == (3,)
    assert view._staff_checks[3].isChecked()


def test_complete_overview_retained(view):
    view.set_document(document())

    before = {
        channel: data.copy()
        for channel, data
        in view.canvas._overview.items()
    }

    view.show_no_staves()

    assert set(view.canvas._overview) == set(before)

    for channel, data in before.items():
        np.testing.assert_array_equal(
            data,
            view.canvas._overview[channel],
        )


def test_horizontal_viewport_preserved(view):
    view.set_document(document())

    view.horizontal_scroll.setValue(4)

    before = view.canvas.viewport

    view.show_no_staves()
    view.show_all_staves()

    assert view.canvas.viewport == before


def test_document_replacement(view):
    view.set_document(document())
    view.show_no_staves()

    view.set_document(document())

    assert len(view.canvas.active_channels) == 8

    view.set_document(None)

    assert view._staff_checks == {}
    assert view.canvas.active_channels == ()


def test_render_filtered_workspace(view, app):
    doc = document()
    original = doc.notes.copy()

    view.set_document(doc)

    view.staves_button.setChecked(True)

    view.family_combo.setCurrentIndex(
        view.family_combo.findData("Strings")
    )

    app.processEvents()

    assert not view.grab().isNull()

    view.show_no_staves()
    app.processEvents()

    assert not view.grab().isNull()

    np.testing.assert_array_equal(
        original, doc.notes
    )
