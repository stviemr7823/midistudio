import mido
import pytest
from midi_studio.midi.dynamics_edit import plan_dynamics, apply_dynamics_plan
from midi_studio.midi.working_copy import WorkingMidi


def specimen():
    midi=mido.MidiFile(type=1,ticks_per_beat=480)
    for ch in (0,1):
        track=midi.add_track()
        track.extend([mido.Message('control_change',channel=ch,control=7,value=90),
                      mido.Message('control_change',channel=ch,control=11,value=110),
                      mido.Message('note_on',channel=ch,note=60,velocity=80,time=480),
                      mido.Message('note_on',channel=ch,note=60,velocity=0,time=480),
                      mido.Message('control_change',channel=ch,control=7,value=60),
                      mido.Message('note_on',channel=ch,note=62,velocity=100),
                      mido.Message('note_off',channel=ch,note=62,time=480),
                      mido.MetaMessage('end_of_track',time=480)])
    return midi


def events(midi, track):
    t=0
    for m in midi.tracks[track]:
        t+=m.time
        yield t,m


def cc_at(midi, ch, cc, tick):
    return [m.value for t,m in events(midi,ch) if t<=tick and m.type=='control_change' and m.control==cc][-1]


@pytest.mark.parametrize('op,v,end,expected',[('set',40,None,[40,40]),('scale',.5,None,[40,50]),('offset',-100,None,[1,1]),('ramp',30,100,[30,65])])
def test_velocity(op,v,end,expected):
    midi=specimen(); plan=plan_dynamics(midi,'velocity',[0],480,1441,op,v,end)
    assert apply_dynamics_plan(midi,plan)
    assert [m.velocity for _,m in events(midi,0) if m.type=='note_on']==[expected[0],0,expected[1]]
    assert [m.velocity for _,m in events(midi,1) if m.type=='note_on']==[80,0,100]


@pytest.mark.parametrize('parameter,cc,original',[('volume',7,60),('expression',11,110)])
def test_controller_restore(parameter,cc,original):
    midi=specimen(); plan=plan_dynamics(midi,parameter,[0],480,1440,'set',30)
    assert apply_dynamics_plan(midi,plan)
    assert cc_at(midi,0,cc,480)==30
    assert cc_at(midi,0,cc,1439)==30
    assert cc_at(midi,0,cc,1440)==original
    assert cc_at(midi,1,cc,1440)==original


def test_controller_scale():
    midi=specimen(); apply_dynamics_plan(midi,plan_dynamics(midi,'volume',[0],480,1440,'scale',.5))
    assert cc_at(midi,0,7,480)==45
    assert cc_at(midi,0,7,960)==30
    assert cc_at(midi,0,7,1440)==60


def test_controller_ramp():
    midi=specimen(); apply_dynamics_plan(midi,plan_dynamics(midi,'expression',[0],480,1440,'ramp',0,127))
    assert cc_at(midi,0,11,480)==0
    assert cc_at(midi,0,11,1439)==127
    assert cc_at(midi,0,11,1440)==110


@pytest.mark.parametrize('parameter',['velocity','volume','expression'])
def test_noop(parameter):
    midi=specimen(); plan=plan_dynamics(midi,parameter,[0],480,1440,'scale',1)
    assert not plan.changed
    assert not apply_dynamics_plan(midi,plan)


def test_stale():
    midi=specimen(); plan=plan_dynamics(midi,'volume',[0],480,1440,'set',30)
    midi.tracks[0][0].value=99
    with pytest.raises(RuntimeError): apply_dynamics_plan(midi,plan)


def test_history(tmp_path):
    path=tmp_path/'test.mid'; specimen().save(path); original=path.read_bytes()
    with WorkingMidi(path) as owner:
        plan=plan_dynamics(mido.MidiFile(owner.working_path),'expression',[0],480,1440,'set',40)
        assert owner.edit(lambda m: apply_dynamics_plan(m,plan),label='Expression')
        assert owner.undo_depth==1
        assert owner.undo()
        assert owner.working_path.read_bytes()==original
        assert owner.redo()
        assert path.read_bytes()==original


def test_preserve_unrelated():
    midi=specimen()
    def witness():
        return [(i,t,m.copy(time=0)) for i in range(2) for t,m in events(midi,i) if not (i==0 and m.type=='control_change' and m.control==7)]
    before=witness()
    apply_dynamics_plan(midi,plan_dynamics(midi,'volume',[0],480,1440,'set',0))
    assert witness()==before


def test_reset_rejected():
    midi=specimen(); midi.tracks[0].insert(0,mido.Message('control_change',control=121,value=0))
    with pytest.raises(ValueError): plan_dynamics(midi,'expression',[0],480,1440,'set',20)
