from types import SimpleNamespace

import numpy as np
import pytest

from PySide6.QtWidgets import QApplication

from midi_studio.midi.measure_map import build_measure_map
from midi_studio.midi.models import NOTE_DTYPE, TempoPoint
from midi_studio.ui.viewport_performance import (
    PerformanceViewport,
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def document():
    notes = np.zeros(5, dtype=NOTE_DTYPE)

    notes["channel"] = [0, 0, 0, 1, 1]
    notes["pitch"] = [60, 64, 67, 43, 48]
    notes["velocity"] = [80, 90, 85, 75, 70]
    notes["start_tick"] = [0, 480, 960, 0, 1440]
    notes["duration_ticks"] = [480, 480, 480, 1440, 480]

    return SimpleNamespace(
        notes=notes,
        measure_map=build_measure_map(480, 1920),
        ticks_per_beat=480,
        tempo_map=[
            TempoPoint(0, 0.0, 120.0, 500000)
        ],
        channels={
            0: SimpleNamespace(display_name="Violin"),
            1: SimpleNamespace(display_name="Cello"),
        },
    )


@pytest.fixture
def view(app):
    widget = PerformanceViewport()
    widget.resize(800, 450)
    yield widget
    widget.close()


def test_empty_workspace(view):
    view.set_document(None)

    assert view.canvas.active_channels == ()
    assert view.canvas.viewport.span == 1


def test_document_load(view, document):
    view.set_document(document)

    assert view.canvas.active_channels == (0, 1)
    assert view.canvas.viewport.total_ticks == 1920
    assert view.canvas.viewport.span == 1920

    index = view.canvas._dynamics
    assert index.attacks(0, 0, 1920) == ((0, 80), (480, 90), (960, 85))
    assert index.attacks(1, 0, 1920) == ((0, 75), (1440, 70))
    assert index.attacks(2, 0, 1920) == ()
    assert index.attacks(0, 480, 960) == ((480, 90),)
    assert index.attacks(1, 480, 1440) == ()
    assert index.attacks(1, 1440, 1920) == ((1440, 70),)


def test_cached_overview(view, document):
    view.set_document(document)

    overview = view.canvas._overview[0]

    assert len(overview) == 512
    assert overview[0] > 0
    assert overview[-1] == 0
    assert not overview.flags.writeable


def test_zoom_and_fit(view, document):
    view.set_document(document)

    view.zoom_slider.setValue(10)

    assert view.canvas.viewport.span == 960

    view.fit_composition()

    assert view.canvas.viewport.start == 0
    assert view.canvas.viewport.span == 1920


def test_visibility_independent_of_mute(view, document):
    view.set_document(document)

    visible = [True] * 16
    muted = [False] * 16
    solo = [False] * 16

    muted[0] = True
    solo[1] = True

    view.set_channel_mix(visible, muted, solo)

    assert view.canvas.active_channels == (0, 1)

    visible[0] = False

    view.set_channel_mix(visible, muted, solo)

    assert view.canvas.active_channels == (1,)


def test_playhead_conversion(view, document):
    view.set_document(document)
    view.set_playhead(0.5)

    assert view.canvas._playhead_tick == pytest.approx(480)


def test_render_without_document(view, app):
    view.show()
    app.processEvents()

    image = view.grab()

    assert not image.isNull()


def test_render_document_without_mutation(
    view, document, app
):
    original = document.notes.copy()

    view.set_document(document)
    view.show()
    app.processEvents()

    image = view.grab()

    assert not image.isNull()

    view.zoom_slider.setValue(20)
    app.processEvents()

    assert not view.grab().isNull()

    np.testing.assert_array_equal(
        original, document.notes
    )


def test_document_replacement(view, document):
    view.set_document(document)
    view.zoom_slider.setValue(20)

    view.set_document(None)

    assert view.canvas.active_channels == ()
    assert view.canvas._overview == {}
    assert view.zoom_slider.value() == 0


def test_empty_note_snapshot(view, document):
    document.notes = np.zeros(0, dtype=NOTE_DTYPE)

    view.set_document(document)

    assert view.canvas.active_channels == ()
    assert view.canvas._overview == {}
