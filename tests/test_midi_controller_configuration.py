import mido
import pytest

from midi_studio.midi.working_copy import WorkingMidi
from midi_studio.midi.inspection.controller_configuration import (
    InitialEffects, configure_initial_effects, read_initial_effects)
from midi_studio.midi.inspection.inventory import inspect_midi

ROUTE = dict(track_index=1, channel=2, midi_port=None)


@pytest.fixture
def document(tmp_path):
    midi = mido.MidiFile(type=1)
    midi.add_track().append(mido.MetaMessage('end_of_track', time=960))
    t = midi.add_track()
    t.extend([mido.Message('program_change', channel=2, program=40),
              mido.Message('note_on', channel=2, note=60, velocity=80),
              mido.Message('control_change', channel=2, control=91, value=12, time=120),
              mido.Message('note_off', channel=2, note=60, time=120),
              mido.MetaMessage('end_of_track', time=480)])
    path = tmp_path / 'source.mid'
    midi.save(path)
    with WorkingMidi(path) as doc:
        yield doc


def state(doc):
    return (doc.working_path.read_bytes(), doc.revision, doc.undo_depth,
            doc.redo_depth, doc.dirty)


def test_atomic_pair_undo_redo(document):
    d = document
    original = d.source_path.read_bytes()
    assert read_initial_effects(d, **ROUTE) == InitialEffects(None, None)
    assert configure_initial_effects(d, **ROUTE, reverb=42, chorus=0)
    assert read_initial_effects(d, **ROUTE) == InitialEffects(42, 0)
    assert d.revision == 1 and d.undo_depth == 1
    assert d.undo_label == 'Initial Reverb / Chorus'
    after = d.working_path.read_bytes()
    assert d.source_path.read_bytes() == original
    assert d.undo()
    assert d.working_path.read_bytes() == original
    assert d.redo()
    assert d.working_path.read_bytes() == after
    assert d.source_path.read_bytes() == original
    midi = mido.MidiFile(d.working_path)
    assert [x.value for x in midi.tracks[1] if x.type == 'control_change'] == [42, 0, 12]


def test_partial_and_noop_preserve_history(document):
    d = document
    assert configure_initial_effects(d, **ROUTE, reverb=0)
    assert read_initial_effects(d, **ROUTE) == InitialEffects(0, None)
    assert configure_initial_effects(d, **ROUTE, chorus=9)
    assert d.undo()
    before = state(d)
    assert not configure_initial_effects(d, **ROUTE, reverb=0)
    assert not configure_initial_effects(d, **ROUTE)
    assert state(d) == before
    assert d.can_redo


@pytest.mark.parametrize('bad', [-1, 128, True, 2.5, '9'])
def test_invalid_second_is_atomic(document, bad):
    before = state(document)
    with pytest.raises(ValueError):
        configure_initial_effects(document, **ROUTE, reverb=42, chorus=bad)
    assert state(document) == before


def test_validator_rejection(document):
    before = state(document)
    def reject(path):
        assert path.is_file()
        raise RuntimeError('reject candidate')
    with pytest.raises(RuntimeError, match='reject candidate'):
        configure_initial_effects(document, **ROUTE, reverb=42, chorus=0, validate=reject)
    assert state(document) == before


def test_ambiguous_second_is_atomic(document):
    def duplicate(midi):
        for _ in range(2):
            midi.tracks[1].insert(1, mido.Message('control_change', channel=2, control=93, value=9))
    document.edit(duplicate)
    before = state(document)
    with pytest.raises(ValueError, match='Ambiguous'):
        configure_initial_effects(document, **ROUTE, reverb=42, chorus=0)
    with pytest.raises(ValueError, match='Ambiguous'):
        read_initial_effects(document, **ROUTE)
    assert state(document) == before


def test_replace_preserves_later_events(document):
    d = document
    configure_initial_effects(d, **ROUTE, reverb=42, chorus=0)
    before = inspect_midi(mido.MidiFile(d.working_path))
    configure_initial_effects(d, **ROUTE, reverb=77, chorus=9)
    after = inspect_midi(mido.MidiFile(d.working_path))
    assert before.event_count == after.event_count
    assert before.tracks[0] == after.tracks[0]
    assert before.tracks[1].events[3:] == after.tracks[1].events[3:]
    assert read_initial_effects(d, **ROUTE) == InitialEffects(77, 9)


def test_closed(document):
    document.close()
    with pytest.raises(RuntimeError):
        configure_initial_effects(document, **ROUTE)
