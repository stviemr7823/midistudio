import io
from dataclasses import replace
import mido
import pytest
from midi_studio.midi.inspection.controller_insert import plan_controller_insert, apply_controller_insert
from midi_studio.midi.inspection.inventory import inspect_midi


def fixture():
    m = mido.MidiFile(type=1)
    m.add_track().extend([mido.Message('program_change', channel=2, program=40), mido.MetaMessage('end_of_track')])
    m.add_track().extend([mido.MetaMessage('midi_port', port=0), mido.Message('note_on', channel=2, note=60, velocity=80, time=120), mido.Message('note_off', channel=2, note=60, time=240), mido.MetaMessage('end_of_track', time=120)])
    return m


def plan(m, **kw):
    args = dict(track_index=1, channel=2, midi_port=0, controller=91, value=42, tick=180)
    args.update(kw)
    return plan_controller_insert(m, **args)


@pytest.mark.parametrize('cc', [7,10,11,64,91,93])
@pytest.mark.parametrize('tick', [0,60,120,180,360,480])
def test_roundtrip(cc,tick):
    m=fixture(); before=inspect_midi(m); p=plan(m, controller=cc,tick=tick)
    assert inspect_midi(m)==before
    assert apply_controller_insert(m,p)
    after=inspect_midi(m); assert after.tracks[0]==before.tracks[0]
    assert after.tracks[1].end_tick==before.tracks[1].end_tick
    events=after.tracks[1].events; e=events[p.index]
    assert (e.absolute_tick,e.value('control'),e.value('value'),e.midi_port)==(tick,cc,42,0)
    def semantic(e): return replace(e,event_index=0,delta_ticks=0)
    assert tuple(map(semantic,events[:p.index]+events[p.index+1:]))==tuple(map(semantic,before.tracks[1].events))
    if tick==120: assert events[p.index+1].message_type=='note_on'
    b=io.BytesIO(); m.save(file=b); b.seek(0); assert inspect_midi(mido.MidiFile(file=b))==after


def test_initial_track():
    m=fixture(); p=plan(m,track_index=0,tick=0); assert apply_controller_insert(m,p)
    assert m.tracks[0][1].type=='control_change'


@pytest.mark.parametrize('kw',[dict(tick=-1),dict(tick=481),dict(tick=True),dict(controller=1),dict(value=128),dict(value=True),dict(channel=3),dict(midi_port=3),dict(track_index=9)])
def test_invalid(kw):
    m=fixture(); before=inspect_midi(m)
    with pytest.raises(ValueError): plan(m,**kw)
    assert inspect_midi(m)==before


def test_stale_duplicate_and_forged():
    m=fixture(); p=plan(m)
    with pytest.raises(RuntimeError): apply_controller_insert(m,replace(p,index=0))
    assert apply_controller_insert(m,p)
    after=inspect_midi(m)
    with pytest.raises(RuntimeError): apply_controller_insert(m,p)
    with pytest.raises(ValueError): plan(m)
    assert inspect_midi(m)==after


def test_port_switch():
    m=fixture(); m.tracks[1].insert(2,mido.MetaMessage('midi_port',port=3,time=0))
    with pytest.raises(ValueError): plan(m,tick=180)


def test_cross_track_note_order():
    m=fixture(); m.tracks[1][1].time=0
    p=plan(m,track_index=0,tick=0); assert apply_controller_insert(m,p)
    assert m.tracks[0][1].type=='control_change'
