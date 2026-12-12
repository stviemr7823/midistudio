import mido
import pytest
from midi_studio.midi.inspection.controller_route import unique_channel_route
from midi_studio.midi.inspection.controller_initial import plan_initial_controller, apply_initial_controller
from midi_studio.midi.inspection.controller_configuration import configure_initial_effects, read_initial_effects, InitialEffects
from midi_studio.midi.inspection.inventory import inspect_midi
from midi_studio.midi.working_copy import WorkingMidi


def quartet():
    m = mido.MidiFile(type=1, ticks_per_beat=192)
    init = m.add_track('Initialization')
    for ch in (4, 3, 2, 1):
        init.append(mido.Message('program_change', channel=ch, program=39+ch))
    for ch in range(1, 5):
        t = m.add_track('Part')
        t.append(mido.MetaMessage('midi_port', port=0))
        t.append(mido.Message('note_on', channel=ch, note=60))
        t.append(mido.Message('control_change', channel=ch, control=91, value=12, time=48))
        t.append(mido.Message('note_off', channel=ch, note=60, time=144))
    return m


@pytest.mark.parametrize('ch', range(1, 5))
def test_split_initialization(ch, tmp_path):
    m = quartet(); path = tmp_path / 'quartet.mid'; m.save(path)
    route = unique_channel_route(m, ch)
    assert route == dict(track_index=0, channel=ch, midi_port=None)
    with WorkingMidi(path) as d:
        before = inspect_midi(mido.MidiFile(d.working_path))
        assert read_initial_effects(d, **route) == InitialEffects(None, None)
        assert configure_initial_effects(d, **route, reverb=100, chorus=0)
        after = inspect_midi(mido.MidiFile(d.working_path))
        assert after.tracks[1:] == before.tracks[1:]
        assert read_initial_effects(d, **route) == InitialEffects(100, 0)
        assert d.undo()
        assert inspect_midi(mido.MidiFile(d.working_path)) == before
        assert d.redo()
        assert inspect_midi(mido.MidiFile(d.working_path)) == after


def test_existing_effect_on_part_track(tmp_path):
    m = quartet(); m.tracks[1].insert(2, mido.Message('control_change', channel=1, control=91, value=23))
    p = tmp_path / 'x.mid'; m.save(p)
    route = unique_channel_route(m, 1)
    with WorkingMidi(p) as d:
        assert read_initial_effects(d, **route) == InitialEffects(23, None)
        assert configure_initial_effects(d, **route, reverb=55, chorus=0)
        assert read_initial_effects(d, **route) == InitialEffects(55, 0)
        updated = mido.MidiFile(d.working_path)
        assert updated.tracks[1][2].value == 55
        assert not configure_initial_effects(d, **route, reverb=55, chorus=0)


def test_duplicate_cross_track():
    m = quartet()
    for ti in (0, 1):
        m.tracks[ti].insert(2, mido.Message('control_change', channel=1, control=91, value=20))
    with pytest.raises(ValueError, match='Ambiguous'):
        plan_initial_controller(m, **unique_channel_route(m, 1), controller=91, value=40)


def test_different_ports_rejected():
    m = quartet(); m.tracks[1][1].port = 2
    with pytest.raises(ValueError): unique_channel_route(m, 1)
    with pytest.raises(ValueError):
        plan_initial_controller(m, track_index=0, channel=1, midi_port=None, controller=91, value=40)


def test_late_initialization_rejected():
    m = quartet(); m.tracks.append(m.tracks.pop(0))
    with pytest.raises(ValueError):
        plan_initial_controller(m, **unique_channel_route(m, 1), controller=91, value=40)
