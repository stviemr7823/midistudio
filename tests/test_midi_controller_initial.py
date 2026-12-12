import io
from dataclasses import replace
import mido
import pytest
from midi_studio.midi.inspection.controller_initial import plan_initial_controller, apply_initial_controller
from midi_studio.midi.inspection.inventory import inspect_midi


def fixture(delay=0, port=None):
    midi = mido.MidiFile(type=1)
    midi.add_track().append(mido.MetaMessage('end_of_track', time=960))
    t = midi.add_track()
    if port is not None:
        t.append(mido.MetaMessage('midi_port', port=port))
    t.extend([mido.Message('program_change', channel=2, program=40),
              mido.Message('note_on', channel=2, note=60, velocity=80, time=delay),
              mido.Message('control_change', channel=2, control=91, value=12, time=120),
              mido.Message('note_off', channel=2, note=60, time=120),
              mido.MetaMessage('end_of_track', time=480)])
    return midi


def plan(midi, **kw):
    args = dict(track_index=1, channel=2, midi_port=None, controller=91, value=42)
    args.update(kw)
    return plan_initial_controller(midi, **args)


@pytest.mark.parametrize('delay', [0, 240])
@pytest.mark.parametrize('port', [None, 0, 3])
@pytest.mark.parametrize('cc', [91, 93])
def test_insert_and_roundtrip(delay, port, cc):
    m = fixture(delay, port)
    before = inspect_midi(m)
    p = plan(m, midi_port=port, controller=cc)
    assert p.operation == 'insert'
    assert inspect_midi(m) == before
    assert apply_initial_controller(m, p)
    after = inspect_midi(m)
    assert after.tracks[0] == before.tracks[0]
    assert after.tracks[1].end_tick == before.tracks[1].end_tick
    e = after.tracks[1].events[p.index]
    assert (e.absolute_tick, e.channel, e.midi_port, e.value('control'), e.value('value')) == (0, 2, port, cc, 42)
    assert tuple(replace(x, event_index=x.event_index-1) for x in after.tracks[1].events[p.index+1:]) == before.tracks[1].events[p.index:]
    assert after.tracks[1].events[:p.index] == before.tracks[1].events[:p.index]
    buf = io.BytesIO(); m.save(file=buf); buf.seek(0)
    assert inspect_midi(mido.MidiFile(file=buf)) == after
    assert not apply_initial_controller(m, plan(m, midi_port=port, controller=cc))
    assert inspect_midi(m) == after


def test_replace_and_both_effects():
    m = fixture()
    apply_initial_controller(m, plan(m))
    apply_initial_controller(m, plan(m, controller=93, value=0))
    before = inspect_midi(m)
    p = plan(m, value=77)
    assert p.operation == 'replace'
    assert apply_initial_controller(m, p)
    assert inspect_midi(m).event_count == before.event_count
    assert [x.value for x in m.tracks[1] if x.type == 'control_change'] == [77, 0, 12]


@pytest.mark.parametrize('kwargs', [{'value': -1}, {'value': 128}, {'value': True}, {'controller': 7}, {'channel': 16}, {'track_index': 0}, {'midi_port': 2}])
def test_invalid(kwargs):
    m = fixture(); before = inspect_midi(m)
    with pytest.raises(ValueError): plan(m, **kwargs)
    assert inspect_midi(m) == before


def test_stale_and_forged():
    m = fixture(); p = plan(m)
    with pytest.raises(RuntimeError): apply_initial_controller(m, replace(p, index=0))
    m.tracks[1][0].program = 41
    before = inspect_midi(m)
    with pytest.raises(RuntimeError): apply_initial_controller(m, p)
    assert inspect_midi(m) == before


def test_ambiguous_duplicate():
    m = fixture(); apply_initial_controller(m, plan(m))
    m.tracks[1].insert(1, mido.Message('control_change', channel=2, control=91, value=42))
    with pytest.raises(ValueError): plan(m)


def test_cross_track_route_and_other_channel():
    m = fixture(); t = m.add_track(); t.append(mido.Message('program_change', channel=3, program=2))
    m.tracks[1].insert(1, mido.Message('control_change', channel=3, control=91, value=99))
    apply_initial_controller(m, plan(m))
    assert any(x.type == 'control_change' and x.channel == 3 and x.value == 99 for x in m.tracks[1])
    t.append(mido.Message('program_change', channel=2, program=2))
    with pytest.raises(ValueError): plan(m)


def test_port_boundary():
    m = fixture(port=3)
    m.tracks[1].insert(2, mido.MetaMessage('midi_port', port=4))
    m.tracks[1].insert(3, mido.MetaMessage('midi_port', port=3))
    apply_initial_controller(m, plan(m, midi_port=3))
    assert inspect_midi(m).tracks[1].events[4].midi_port == 3
