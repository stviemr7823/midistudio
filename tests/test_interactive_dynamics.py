from unittest.mock import patch
import pytest
import mido
from test_interactive_tempo import app, owner, workspace, window
from midi_studio.ui import main_window as main

@pytest.fixture
def dynamics(workspace, window):
    window._dynamics_pending = None
    workspace.dynamics_preview_requested.connect(lambda request: main.MainWindow._preview_dynamics_transaction(window, request))
    workspace.dynamics_apply_requested.connect(lambda: main.MainWindow._apply_dynamics_transaction(window))
    workspace.dynamics_cancel_requested.connect(lambda: main.MainWindow._cancel_dynamics_transaction(window))
    workspace.canvas.set_selected_channels([2])
    return workspace

@pytest.mark.parametrize("parameter,value", [("velocity", 45), ("volume", 65), ("expression", 55)])
def test_preview_and_apply(dynamics, window, owner, parameter, value):
    dynamics.dynamics_combo.setCurrentIndex(dynamics.dynamics_combo.findData(parameter))
    dynamics.dynamics_value.setValue(value)
    before = owner.working_path.read_bytes()
    dynamics.dynamics_preview_button.click()
    assert window._dynamics_pending is not None
    assert owner.working_path.read_bytes() == before
    assert dynamics.dynamics_apply_button.isEnabled()
    assert not dynamics.canvas.grab().isNull()
    with patch.object(main.MainWindow, "_refresh_after_transaction") as refresh:
        assert main.MainWindow._apply_dynamics_transaction(window)
        refresh.assert_called_once()
    assert owner.undo_depth == 1
    assert owner.undo()
    assert owner.working_path.read_bytes() == before

def test_selection_change_cancels(dynamics, window, owner):
    dynamics.dynamics_value.setValue(45)
    dynamics.dynamics_preview_button.click()
    assert window._dynamics_pending is not None
    dynamics.canvas.clear_instrument_selection()
    assert window._dynamics_pending is None
    assert not dynamics.dynamics_apply_button.isEnabled()
    assert owner.undo_depth == 0

def test_parameter_change_cancels(dynamics, window):
    dynamics.dynamics_value.setValue(45)
    dynamics.dynamics_preview_button.click()
    dynamics.dynamics_combo.setCurrentIndex(dynamics.dynamics_combo.findData("volume"))
    assert window._dynamics_pending is None

def test_playback_disables(dynamics, window):
    dynamics.dynamics_value.setValue(45)
    dynamics.dynamics_preview_button.click()
    dynamics.set_tempo_edit_allowed(False)
    assert window._dynamics_pending is None
    assert not dynamics.dynamics_preview_button.isEnabled()
