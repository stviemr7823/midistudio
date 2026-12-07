"""Shared Performance Editor transport qualification."""

import pytest

from PySide6.QtWidgets import QApplication

from midi_studio.ui.transport_bar import TransportBar
from midi_studio.ui.performance_window import (
    PerformanceWindow,
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def pair(app):
    primary = TransportBar()
    secondary = TransportBar()

    primary.mirror_state_to(secondary)

    yield primary, secondary

    secondary.close()
    primary.close()


def test_initial_state_synchronized(pair):
    primary, secondary = pair

    assert (
        primary.play_btn.isEnabled()
        == secondary.play_btn.isEnabled()
    )

    assert primary.time_lbl.text() == (
        secondary.time_lbl.text()
    )

    assert primary.gain_slider.value() == (
        secondary.gain_slider.value()
    )


def test_late_attachment_receives_state(app):
    primary = TransportBar()
    secondary = TransportBar()

    primary.set_enabled_state(True)
    primary.set_duration(200)
    primary.set_position(50, 25, 2)
    primary.set_playing(True)
    primary.set_gain(0.45)

    primary.mirror_state_to(secondary)

    assert secondary.play_btn.isEnabled()
    assert secondary.play_btn.text() == "Pause"
    assert secondary.time_lbl.text() == (
        "00:50 / 03:20"
    )
    assert secondary.bar_lbl.text() == "Bar 25:2"
    assert secondary.scrubber.value() == 250
    assert secondary.gain_slider.value() == 45

    secondary.close()
    primary.close()


def test_enabled_state(pair):
    primary, secondary = pair

    primary.set_enabled_state(True)

    assert secondary.play_btn.isEnabled()
    assert secondary.stop_btn.isEnabled()
    assert secondary.scrubber.isEnabled()

    primary.set_enabled_state(False)

    assert not secondary.play_btn.isEnabled()
    assert not secondary.stop_btn.isEnabled()
    assert not secondary.scrubber.isEnabled()


def test_duration_and_position(pair):
    primary, secondary = pair

    primary.set_duration(200)
    primary.set_position(50, 25, 2)

    assert secondary.time_lbl.text() == (
        "00:50 / 03:20"
    )

    assert secondary.bar_lbl.text() == "Bar 25:2"

    assert secondary.scrubber.value() == 250


def test_play_pause_state(pair):
    primary, secondary = pair

    primary.set_playing(True)
    assert secondary.play_btn.text() == "Pause"

    primary.set_playing(False)
    assert secondary.play_btn.text() == "Play"


def test_stop_state(pair):
    primary, secondary = pair

    primary.set_duration(100)
    primary.set_position(50, 20, 1)
    primary.set_playing(True)

    primary.set_playing(False)
    primary.set_position(0, 1, 1)

    assert secondary.play_btn.text() == "Play"
    assert secondary.scrubber.value() == 0
    assert secondary.bar_lbl.text() == "Bar 1:1"


def test_zero_duration_reset(pair):
    primary, secondary = pair

    primary.set_duration(100)
    primary.set_position(100, 20, 1)

    primary.set_duration(0)

    assert secondary.scrubber.value() == 0

    assert secondary.time_lbl.text() == (
        "00:00 / 00:00"
    )


def test_primary_gain_mirrored(pair):
    primary, secondary = pair

    primary.set_gain(0.31)

    assert secondary.gain_slider.value() == 31

    assert secondary.gain_lbl.text() == "Gain 0.31"


def test_primary_user_gain_mirrored(pair):
    primary, secondary = pair

    primary.gain_slider.setValue(74)

    assert secondary.gain_slider.value() == 74


def test_secondary_gain_request(pair):
    primary, secondary = pair

    observed = []

    def handle_gain(value):
        observed.append(value)
        primary.set_gain(value)

    secondary.gain_changed.connect(handle_gain)

    secondary.gain_slider.setValue(45)

    assert observed == [0.45]
    assert primary.gain_slider.value() == 45
    assert secondary.gain_slider.value() == 45


def test_state_updates_do_not_request_actions(pair):
    primary, secondary = pair
    observed = []

    secondary.play_pause_clicked.connect(
        lambda: observed.append("play")
    )

    secondary.stop_clicked.connect(
        lambda: observed.append("stop")
    )

    secondary.seek_requested.connect(
        lambda sec: observed.append(sec)
    )

    secondary.gain_changed.connect(
        lambda gain: observed.append(gain)
    )

    primary.set_enabled_state(True)
    primary.set_duration(100)
    primary.set_playing(True)
    primary.set_position(20, 4, 1)
    primary.set_gain(0.70)

    assert observed == []


def test_secondary_buttons_request_once(pair):
    primary, secondary = pair

    primary.set_enabled_state(True)

    observed = []

    secondary.play_pause_clicked.connect(
        lambda: observed.append("play")
    )

    secondary.stop_clicked.connect(
        lambda: observed.append("stop")
    )

    secondary.play_btn.click()
    secondary.stop_btn.click()

    assert observed == ["play", "stop"]


def test_secondary_seek_request(pair):
    primary, secondary = pair

    primary.set_duration(200)

    observed = []

    secondary.seek_requested.connect(
        observed.append
    )

    secondary._on_press()
    secondary.scrubber.setValue(600)
    secondary._on_release()

    assert observed == [120.0]


def test_scrubbing_not_overwritten(pair):
    primary, secondary = pair

    primary.set_duration(100)

    secondary._on_press()
    secondary.scrubber.setValue(700)

    primary.set_position(30, 12, 1)

    assert secondary.scrubber.value() == 700

    secondary._on_release()

    primary.set_position(70, 28, 1)

    assert secondary.scrubber.value() == 700


def test_performance_window_contains_transport(app):
    window = PerformanceWindow()

    assert isinstance(
        window.transport, TransportBar
    )

    assert window.workspace is not None

    window.close()


def test_close_editor_does_not_request_stop(app):
    window = PerformanceWindow()

    observed = []

    window.transport.stop_clicked.connect(
        lambda: observed.append("stop")
    )

    window.open_editor()
    window.transport.set_playing(True)
    window.close()

    assert observed == []

    assert window.transport.play_btn.text() == "Pause"


def test_reopen_receives_current_state(app):
    primary = TransportBar()
    window = PerformanceWindow()

    primary.mirror_state_to(window.transport)

    window.open_editor()
    window.close()

    primary.set_duration(120)
    primary.set_position(60, 20, 1)
    primary.set_playing(True)

    window.open_editor()

    assert window.transport.play_btn.text() == "Pause"

    assert window.transport.time_lbl.text() == (
        "01:00 / 02:00"
    )

    window.close()
    primary.close()
