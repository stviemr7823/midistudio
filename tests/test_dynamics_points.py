import mido
import pytest
from midi_studio.midi.dynamics_edit import dynamics_points, plan_dynamics_point, apply_dynamics_plan


def specimen():
    m=mido.MidiFile(type=0,ticks_per_beat=480)
    t=m.add_track()
    t.extend([mido.Message('note_on',channel=2,note=60,velocity=80),mido.Message('note_on',channel=2,note=64,velocity=90),mido.Message('control_change',channel=2,control=7,value=100),mido.Message('control_change',channel=2,control=7,value=80,time=480),mido.Message('note_on',channel=2,note=60,velocity=0,time=480),mido.Message('note_off',channel=2,note=64)])
    return m


def test_single_attack():
    m=specimen(); p=dynamics_points(m,'velocity')[0]
    assert apply_dynamics_plan(m,plan_dynamics_point(m,'velocity',2,'move',p,0,45))
    assert [p.value for p in dynamics_points(m,'velocity')]==[45,90]
    assert any(msg.type=="note_on" and msg.note==60 and msg.velocity==0 for msg in m.tracks[0])


def test_velocity_position_rejected():
    m=specimen(); p=dynamics_points(m,'velocity')[0]
    with pytest.raises(ValueError): plan_dynamics_point(m,'velocity',2,'move',p,10,45)


def test_controller_insert_move_delete():
    m=specimen()
    assert apply_dynamics_plan(m,plan_dynamics_point(m,'volume',2,'insert',tick=240,value=60))
    p=dynamics_points(m,'volume')[1]
    assert apply_dynamics_plan(m,plan_dynamics_point(m,'volume',2,'move',p,300,65))
    p=dynamics_points(m,'volume')[1]
    assert (p.tick,p.value)==(300,65)
    assert apply_dynamics_plan(m,plan_dynamics_point(m,'volume',2,'delete',p))
    assert [p.tick for p in dynamics_points(m,'volume')]==[0,480]


def test_occupied_controller():
    m=specimen()
    with pytest.raises(ValueError): plan_dynamics_point(m,'volume',2,'insert',tick=480,value=60)
