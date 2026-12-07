from unittest.mock import patch
import mido
import pytest
from test_interactive_dynamics import app, owner, workspace, window, dynamics
from midi_studio.ui import main_window as main

@pytest.mark.parametrize("clear,percent", [(True,110),(False,90)])
def test_whole_channel_scale(dynamics, window, owner, clear, percent):
    if clear:
        dynamics.canvas.clear_selection()
    before = owner.working_path.read_bytes()
    original = mido.MidiFile(owner.working_path)
    button = dynamics.channel_up_button if percent == 110 else dynamics.channel_down_button
    assert button.isEnabled()
    with patch.object(main.MainWindow, "_refresh_after_transaction") as refresh:
        button.click()
        refresh.assert_called_once()
    assert owner.undo_depth == 1
    expected = []
    actual = []
    for track in original.tracks:
        for msg in track:
            if msg.type == "note_on" and msg.velocity > 0 and msg.channel == 2:
                msg.velocity = max(1, min(127, round(msg.velocity * percent / 100)))
            expected.append(msg.dict())
    for track in mido.MidiFile(owner.working_path).tracks:
        actual.extend(msg.dict() for msg in track)
    assert actual == expected
    assert owner.undo()
    assert owner.working_path.read_bytes() == before

def test_quick_scale_requires_channel(dynamics, window):
    dynamics.canvas.clear_instrument_selection()
    assert not dynamics.channel_up_button.isEnabled()
    assert not dynamics.channel_down_button.isEnabled()

def test_quick_scale_disabled_during_playback(dynamics, window):
    dynamics.set_tempo_edit_allowed(False)
    assert not dynamics.channel_up_button.isEnabled()
    assert not dynamics.channel_down_button.isEnabled()
