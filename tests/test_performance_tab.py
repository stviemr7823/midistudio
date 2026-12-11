"""Qualification of the shared visualization/editing pane."""

from types import SimpleNamespace

import numpy as np
import pytest

from PySide6.QtWidgets import QApplication, QWidget

from midi_studio.midi.measure_map import build_measure_map
from midi_studio.midi.models import NOTE_DTYPE, TempoPoint
from midi_studio.ui.viewport_tabs import TabbedViewport3D


class VelocityWitness(QWidget):
    """Avoid requiring an OpenGL context for tab dispatch tests."""

    def __init__(self):
        super().__init__()
        self.document = None
        self.playhead = None
        self.mix = None
        self.diagnostics = None

    def set_document(self, doc):
        self.document = doc

    def set_playhead(self, sec, playing=False):
        self.playhead = (sec, playing)

    def set_channel_mix(self, visible, muted, solo):
        self.mix = (visible, muted, solo)

    def set_diagnostics(self, diagnostics):
        self.diagnostics = diagnostics


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def host(app):
    widget = TabbedViewport3D(VelocityWitness())
    widget.resize(1000, 500)

    yield widget

    widget.harmony_view.set_active(False)
    widget.performance_window.close()
    widget.close()


def make_document():
    notes = np.zeros(4, dtype=NOTE_DTYPE)

    notes["channel"] = [0, 0, 1, 1]
    notes["pitch"] = [60, 64, 48, 55]
    notes["velocity"] = [80, 90, 70, 75]
    notes["start_tick"] = [0, 480, 0, 960]
    notes["duration_ticks"] = [480, 480, 960, 960]

    return SimpleNamespace(
        notes=notes,
        ticks_per_beat=480,
        measure_map=build_measure_map(480, 1920),
        tempo_map=[
            TempoPoint(0, 0.0, 120.0, 500000),
        ],
        channels={
            0: SimpleNamespace(display_name="Violin"),
            1: SimpleNamespace(display_name="Cello"),
        },
    )


def test_tab_order(host):
    assert [
        host.tab_bar.tabText(i)
        for i in range(host.tab_bar.count())
    ] == ["Velocity", "Pitch", "Rhythm", "Harmony"]

    assert host.stack.count() == 6
    assert len(host._views) == 7

    assert host.stack.indexOf(
        host.performance_view
    ) == -1


def test_performance_tab_selection(host):
    before = host.stack.currentWidget()

    host.open_performance_editor()

    assert host.performance_window.isWindow()
    assert host.performance_window.isVisible()
    assert host.stack.currentWidget() is before


def test_programmatic_selection(host):
    host.set_view_mode("velocity_bars")
    before = host.stack.currentWidget()

    for mode in ("performance", "Performance"):
        host.set_view_mode(mode)

        assert host.performance_window.isVisible()
        assert host.stack.currentWidget() is before


def test_existing_view_routing(host):
    from midi_studio.ui.viewport_pitch import PitchViewport
    from midi_studio.ui.viewport_melodic import MelodicViewport

    pitch = next(w for w in host._views if isinstance(w, PitchViewport))
    runs = next(w for w in host._views if isinstance(w, MelodicViewport))
    cases = [
        ("velocity_bars", 0, host.viewport),
        ("pitch_contour", 1, pitch),
        ("melodic_runs", 1, runs),
        ("melodic_analysis", 1, host.melodic_analysis_view),
        ("motivic_analysis", 1, host.melodic_analysis_view),
        ("rhythm", 2, host.rhythm_view),
        ("harmony", 3, host.harmony_view),
    ]

    for mode, tab_index, widget in cases:
        host.set_view_mode(mode)

        assert host.tab_bar.currentIndex() == tab_index
        assert host.stack.currentWidget() is widget
        if tab_index == 1:
            assert host.pitch_mode_combo.currentData() == mode


def test_view_mode_signal(host):
    observed = []
    host.view_mode_changed.connect(observed.append)

    host.set_view_mode("performance")
    assert observed == []

    host.set_view_mode("harmony")
    assert observed[-1] == "harmony"


def test_harmony_activation(host, monkeypatch):
    observed = []

    monkeypatch.setattr(
        host.harmony_view,
        "set_active",
        observed.append,
    )

    host.set_view_mode("harmony")
    host.set_view_mode("performance")

    # Opening an independent window does not deactivate
    # the main application's current visualization.
    assert observed == [True]

    host.set_view_mode("velocity_bars")
    assert observed == [True, False]


def isolate_other_document_handlers(host, monkeypatch):
    """The standalone fixtures exercise Performance only.

    Other views may require a complete application document.
    Their own regression tests cover their document contracts.
    """

    for widget in host._views:
        if widget not in (
            host.viewport,
            host.performance_view,
        ):
            monkeypatch.setattr(
                widget,
                "set_document",
                lambda doc: None,
            )


def test_document_dispatch(host, monkeypatch):
    isolate_other_document_handlers(host, monkeypatch)

    doc = make_document()

    host.set_document(doc)

    assert host.viewport.document is doc
    assert host.performance_view.canvas._doc is doc
    assert host.performance_view.canvas.active_channels == (
        0, 1
    )


def test_playhead_dispatch(host, monkeypatch):
    isolate_other_document_handlers(host, monkeypatch)

    host.set_document(make_document())

    host.set_playhead(0.5, playing=True)

    assert host.viewport.playhead == (0.5, True)

    assert host.performance_view.canvas._playhead_tick == \
        pytest.approx(480)


def test_visibility_dispatch(host, monkeypatch):
    isolate_other_document_handlers(host, monkeypatch)

    host.set_document(make_document())

    visible = [True] * 16
    muted = [False] * 16
    solo = [False] * 16

    visible[0] = False

    host.set_channel_mix(visible, muted, solo)

    assert host.performance_view.canvas.active_channels == (
        1,
    )

    assert host.viewport.mix == (visible, muted, solo)


def test_document_replacement(host, monkeypatch):
    isolate_other_document_handlers(host, monkeypatch)

    first = make_document()
    second = make_document()

    host.set_document(first)

    host.performance_view.zoom_slider.setValue(20)

    host.set_document(second)

    assert host.performance_view.canvas._doc is second
    assert host.performance_view.zoom_slider.value() == 0

    host.set_document(None)

    assert host.performance_view.canvas._doc is None
    assert host.performance_view.canvas.active_channels == ()


def test_tab_switch_preserves_zoom(host, monkeypatch):
    isolate_other_document_handlers(host, monkeypatch)

    host.set_document(make_document())
    host.set_view_mode("performance")

    host.performance_view.zoom_slider.setValue(20)

    before = host.performance_view.canvas.viewport

    host.set_view_mode("velocity_bars")
    host.set_view_mode("performance")

    assert host.performance_view.canvas.viewport == before


def test_camera_control_visibility(host):
    control = QWidget()
    host.install_camera_control(control)

    assert not control.isHidden()

    host.set_view_mode("performance")
    assert not control.isHidden()

    host.set_view_mode("pitch_contour")

    assert not host.pitch_mode_combo.isHidden()
    assert control.isHidden()

    host.set_view_mode("velocity_bars")
    assert not control.isHidden()


def test_integrated_render(host, app, monkeypatch):
    isolate_other_document_handlers(host, monkeypatch)

    doc = make_document()
    original = doc.notes.copy()

    host.set_document(doc)
    host.open_performance_editor()

    app.processEvents()

    assert not host.performance_window.grab().isNull()

    np.testing.assert_array_equal(
        original, doc.notes
    )


def test_window_nonmodal(host):
    from PySide6.QtCore import Qt

    assert (
        host.performance_window.windowModality()
        == Qt.WindowModality.NonModal
    )


def test_single_window_reused(host):
    first = host.performance_window

    host.open_performance_editor()
    first.close()

    assert first.isHidden()

    host.open_performance_editor()

    assert host.performance_window is first
    assert first.isVisible()


def test_close_reopen_preserves_workspace(
    host, monkeypatch
):
    isolate_other_document_handlers(host, monkeypatch)

    doc = make_document()
    host.set_document(doc)
    host.open_performance_editor()

    host.performance_view.zoom_slider.setValue(20)
    before = host.performance_view.canvas.viewport

    host.performance_window.close()
    host.open_performance_editor()

    assert host.performance_view.canvas._doc is doc
    assert host.performance_view.canvas.viewport == before


def test_hidden_window_receives_document(
    host, monkeypatch
):
    isolate_other_document_handlers(host, monkeypatch)

    host.performance_window.close()

    doc = make_document()
    host.set_document(doc)
    host.set_playhead(0.5)

    assert host.performance_view.canvas._doc is doc

    assert host.performance_view.canvas._playhead_tick == (
        pytest.approx(480)
    )

    host.open_performance_editor()

    assert host.performance_view.canvas._doc is doc
