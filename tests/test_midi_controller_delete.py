import io
from dataclasses import replace
import mido
import pytest
from midi_studio.midi.inspection import controller_delete as deletion
from midi_studio.midi.inspection.inventory import inspect_midi
from midi_studio.midi.inspection.controller_insert import plan_controller_insert, apply_controller_insert


def fixture():
    m = mido.MidiFile(type=1)
    m.add_track().extend([mido.Message('program_change', channel=2, program=40), mido.MetaMessage('end_of_track')])
    m.add_track().extend([mido.MetaMessage('midi_port', port=0), mido.Message('note_on', channel=2, note=60, velocity=80, time=120), mido.Message('note_off', channel=2, note=60, time=240), mido.MetaMessage('end_of_track', time=120)])
    return m


@pytest.mark.parametrize('cc', [7,10,11,64,91,93])
@pytest.mark.parametrize('tick', [0,60,120,180,360,480])
def test_insert_delete_identity(cc, tick):
    m = fixture(); before = inspect_midi(m)
    p = plan_controller_insert(m, track_index=1, channel=2, midi_port=0, controller=cc, value=42, tick=tick)
    apply_controller_insert(m,p)
    inserted = inspect_midi(m)
    target = inserted.tracks[1].events[p.index]
    d = deletion.plan_controller_delete(m,target)
    assert inspect_midi(m) == inserted
    assert deletion.apply_controller_delete(m,d)
    assert inspect_midi(m) == before
    b = io.BytesIO(); m.save(file=b); b.seek(0)
    assert inspect_midi(mido.MidiFile(file=b)) == before


def test_duplicate_exact_identity():
    m = fixture(); t = m.tracks[1]
    t.insert(1,mido.Message('control_change',channel=2,control=91,value=1))
    t.insert(2,mido.Message('control_change',channel=2,control=91,value=2))
    target = inspect_midi(m).tracks[1].events[2]
    deletion.apply_controller_delete(m,deletion.plan_controller_delete(m,target))
    assert t[1].value == 1 and t[2].type == 'note_on'


def test_stale_and_invalid():
    m=fixture(); t=m.tracks[1]; t.insert(1,mido.Message('control_change',channel=2,control=91,value=1))
    inv=inspect_midi(m); target=inv.tracks[1].events[1]; p=deletion.plan_controller_delete(m,target)
    with pytest.raises(ValueError): deletion.plan_controller_delete(m,inv.tracks[1].events[2])
    with pytest.raises(RuntimeError): deletion.plan_controller_delete(m,replace(target,absolute_tick=7))
    t[1].value=2; changed=inspect_midi(m)
    with pytest.raises(RuntimeError): deletion.apply_controller_delete(m,p)
    assert inspect_midi(m)==changed


def test_rollback(monkeypatch):
    m=fixture(); t=m.tracks[1]; t.insert(1,mido.Message('control_change',channel=2,control=91,value=1))
    inv=inspect_midi(m); p=deletion.plan_controller_delete(m,inv.tracks[1].events[1])
    monkeypatch.setattr(deletion,'expected_controller_delete_inventory',lambda plan: inv)
    with pytest.raises(RuntimeError): deletion.apply_controller_delete(m,p)
    assert inspect_midi(m)==inv


def test_no_following_event():
    m=fixture(); t=m.tracks[1]; t.pop(); t.append(mido.Message('control_change',channel=2,control=91,value=1,time=12))
    inv=inspect_midi(m)
    with pytest.raises(ValueError): deletion.plan_controller_delete(m,inv.tracks[1].events[-1])
    assert inspect_midi(m)==inv
