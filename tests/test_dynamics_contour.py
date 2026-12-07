import mido
import pytest
from unittest.mock import patch
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from test_interactive_dynamics import app, owner, workspace, window, dynamics
from midi_studio.midi.dynamics_edit import plan_dynamics, apply_dynamics_plan
from midi_studio.ui import main_window as main

@pytest.mark.parametrize("parameter", ["velocity", "volume", "expression"])
def test_contour_engine(owner, parameter):
    midi = mido.MidiFile(owner.working_path)
    plan = plan_dynamics(midi, parameter, [2], 1920, 3840, "contour", [(1920,40),(2880,80),(3839,50)])
    assert plan.changed
    assert apply_dynamics_plan(midi, plan)
    tick = 0
    values = []
    for track in midi.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if getattr(msg,"channel",None) != 2 or not 1920 <= tick < 3840:
                continue
            if parameter == "velocity" and msg.type == "note_on" and msg.velocity:
                values.append(msg.velocity)
            elif msg.type == "control_change" and msg.control == {"volume":7,"expression":11}.get(parameter):
                values.append(msg.value)
    assert values and values[0] == 40 and max(values) == 80

@pytest.mark.parametrize("cancel", [False, True])
def test_draw_gesture(dynamics, window, owner, cancel):
    dynamics.dynamics_draw_begin_requested.connect(lambda: main.MainWindow._begin_dynamics_draw_transaction(window))
    dynamics.draw_dynamics_button.setChecked(True)
    canvas = dynamics.canvas
    channel,y,height = next(lane for lane in canvas.lane_geometry() if lane[0]==2)
    rect = canvas.tempo_rect()
    x = rect.left()+canvas.viewport.tick_to_x(2400,rect.width())
    pos = QPoint(round(x),round(y+height*0.7))
    with patch.object(main.MainWindow,"_refresh_after_transaction"):
        QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=pos)
        assert canvas._dynamics_stroke is not None
        assert owner.revision == 0
        if cancel:
            QTest.keyClick(canvas,Qt.Key.Key_Escape)
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=pos)
    assert owner.undo_depth == (0 if cancel else 1)
