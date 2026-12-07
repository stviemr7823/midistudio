import mido
from midi_studio.ui.dynamics_geometry import DynamicsIndex


def test_attacks_half_open_and_polyphonic():
    notes = [dict(channel=2, start_tick=10, velocity=v) for v in (0, 40, 90)]
    index = DynamicsIndex(notes)
    assert index.attacks(2, 10, 11) == ((10, 40), (10, 90))
    assert index.attacks(2, 0, 10) == ()
    assert index.attacks(1, 0, 100) == ()


def test_controller_steps_and_defaults():
    midi = mido.MidiFile()
    track = midi.add_track()
    track.append(mido.Message("control_change", channel=2, control=11, value=80, time=10))
    track.append(mido.Message("control_change", channel=2, control=11, value=60, time=10))
    index = DynamicsIndex(midi=midi)
    assert index.steps("expression", 2, 15, 30) == ((15, 80), (20, 80), (20, 60), (30, 60))
    assert index.steps("volume", 2, 0, 30) == ((0, 100), (30, 100))
    assert index.steps("expression", 1, 0, 30) == ((0, 127), (30, 127))


def test_reset_and_missing_source_not_guessed():
    midi = mido.MidiFile()
    midi.add_track().append(mido.Message("control_change", channel=2, control=121, value=0))
    assert DynamicsIndex(midi=midi).steps("volume", 2, 0, 30) == ()
    assert DynamicsIndex().steps("volume", 2, 0, 30) == ()


def test_workspace_parameter_switch(qt_app=None):
    from PySide6.QtWidgets import QApplication
    from midi_studio.ui.viewport_performance import PerformanceViewport
    app = QApplication.instance() or QApplication([])
    widget = PerformanceViewport()
    try:
        assert widget.canvas.dynamics_parameter == "velocity"
        for parameter in ("volume", "expression", "velocity"):
            widget.dynamics_combo.setCurrentIndex(widget.dynamics_combo.findData(parameter))
            assert widget.canvas.dynamics_parameter == parameter
    finally:
        widget.close()
