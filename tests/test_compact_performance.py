from unittest.mock import patch
from test_interactive_dynamics import app, owner, workspace, window, dynamics
from midi_studio.ui import main_window as main


def test_compact_direct_and_contextual(dynamics):
    dynamics.enable_compact_editor()
    assert all(panel.isHidden() for panel in dynamics._compact_panels)
    assert dynamics.canvas._point_mode and dynamics.canvas._dp_mode
    dynamics._show_compact_panel(dynamics._compact_panels[4])
    assert not dynamics.canvas._dp_mode
    dynamics._show_compact_panel(None)
    assert dynamics.canvas._dp_mode
    dynamics.set_tempo_edit_allowed(False)
    assert not dynamics.canvas._dp_mode and not dynamics.canvas._point_mode


def test_compact_whole_staff_factor(dynamics, owner):
    dynamics.enable_compact_editor()
    dynamics.canvas.clear_selection()
    with patch("midi_studio.ui.viewport_performance.QInputDialog.getText", return_value=("1.10", True)):
        with patch.object(main.MainWindow, "_refresh_after_transaction"):
            dynamics._adjust_staff_dialog()
    assert owner.undo_depth == 1
    assert owner.undo()


def test_compact_select_all_toggle(dynamics):
    dynamics.enable_compact_editor()
    dynamics.canvas.clear_instrument_selection()
    dynamics._toggle_all_staves()
    assert set(dynamics.canvas.selected_channels) == set(dynamics.canvas.available_channels)
    dynamics._toggle_all_staves()
    assert not dynamics.canvas.selected_channels


def test_compact_fit_staves(dynamics):
    dynamics.enable_compact_editor()
    dynamics._fit_staves_to_window()
    assert 36 <= dynamics.canvas.staff_height <= 192
    assert dynamics.canvas.vertical_offset == 0


def test_compact_status_summary(dynamics):
    dynamics.enable_compact_editor()
    dynamics.canvas.clear_instrument_selection()
    assert dynamics.instrument_selection_label.text() in dynamics.compact_status.text()
    dynamics._toggle_all_staves()
    assert dynamics.instrument_selection_label.text() in dynamics.compact_status.text()
