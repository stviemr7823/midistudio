"""Deterministic shared MIDI transaction history."""

from unittest.mock import patch

import mido
import pytest

from midi_studio.midi.working_copy import WorkingMidi


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "composition.mid"

    midi = mido.MidiFile(type=1)

    track = midi.add_track("Instrument")

    track.append(mido.Message(
        "program_change",
        channel=2,
        program=40,
    ))

    track.append(mido.Message(
        "note_on",
        channel=2,
        note=60,
        velocity=80,
    ))

    track.append(mido.Message(
        "note_off",
        channel=2,
        note=60,
        velocity=0,
        time=480,
    ))

    midi.save(str(path))

    return path


@pytest.fixture
def doc(source):
    with WorkingMidi(source) as document:
        yield document


def change_program(program):
    def transform(midi):
        for track in midi.tracks:
            for message in track:
                if message.type == "program_change":
                    message.program = program

    return transform


def content(doc):
    return doc.working_path.read_bytes()


def state(doc):
    return (
        content(doc),
        doc.revision,
        doc.dirty,
        doc.fingerprint,
        doc.undo_depth,
        doc.redo_depth,
        doc.undo_label,
        doc.redo_label,
        doc.history_bytes,
    )


def test_initial_history_empty(doc):
    assert not doc.can_undo
    assert not doc.can_redo

    assert doc.undo_label is None
    assert doc.redo_label is None

    assert doc.history_bytes == 0


def test_empty_history_operations(doc):
    before = state(doc)

    assert not doc.undo()
    assert not doc.redo()

    assert state(doc) == before


def test_edit_records_history(doc):
    original = content(doc)

    assert doc.edit(
        change_program(71),
        label="Change Instrument",
    )

    assert doc.can_undo
    assert not doc.can_redo

    assert doc.undo_label == "Change Instrument"
    assert doc.undo_depth == 1

    assert doc.history_bytes == len(original)


def test_exact_undo_redo(doc):
    original = content(doc)

    doc.edit(change_program(71))

    modified = content(doc)

    assert doc.undo()
    assert content(doc) == original
    assert not doc.dirty

    assert doc.redo()
    assert content(doc) == modified
    assert doc.dirty


def test_revision_is_monotonic(doc):
    doc.edit(change_program(71))

    assert doc.revision == 1

    doc.undo()

    assert doc.revision == 2

    doc.redo()

    assert doc.revision == 3


def test_multiple_transactions(doc):
    snapshots = [content(doc)]

    for program in (41, 42, 43):
        doc.edit(change_program(program))
        snapshots.append(content(doc))

    for expected in reversed(snapshots[:-1]):
        assert doc.undo()
        assert content(doc) == expected

    for expected in snapshots[1:]:
        assert doc.redo()
        assert content(doc) == expected


def test_labels_follow_transactions(doc):
    doc.edit(
        change_program(41),
        label="First edit",
    )

    doc.edit(
        change_program(42),
        label="Second edit",
    )

    assert doc.undo_label == "Second edit"

    doc.undo()

    assert doc.undo_label == "First edit"
    assert doc.redo_label == "Second edit"

    doc.undo()

    assert doc.redo_label == "First edit"


def test_branch_discards_redo(doc):
    doc.edit(change_program(41))
    doc.edit(change_program(42))

    doc.undo()

    assert doc.can_redo

    doc.edit(change_program(55))

    assert not doc.can_redo
    assert doc.undo_depth == 2


def test_noop_preserves_redo(doc):
    doc.edit(change_program(41))
    doc.edit(change_program(42))

    doc.undo()

    before = state(doc)

    assert not doc.edit(change_program(41))

    assert state(doc) == before


def test_failed_transform_preserves_history(doc):
    doc.edit(change_program(41))

    before = state(doc)

    def reject(midi):
        raise ValueError("Rejected")

    with pytest.raises(ValueError):
        doc.edit(reject)

    assert state(doc) == before


def test_failed_validation_preserves_history(doc):
    doc.edit(change_program(41))
    doc.undo()

    before = state(doc)

    def reject(candidate):
        raise ValueError("Rejected")

    with pytest.raises(ValueError):
        doc.edit(
            change_program(42),
            validate=reject,
        )

    assert state(doc) == before


def test_failed_undo_validation(doc):
    doc.edit(change_program(41))

    before = state(doc)

    def reject(candidate):
        raise ValueError("Rejected")

    with pytest.raises(ValueError):
        doc.undo(validate=reject)

    assert state(doc) == before


def test_failed_redo_validation(doc):
    doc.edit(change_program(41))
    doc.undo()

    before = state(doc)

    def reject(candidate):
        raise ValueError("Rejected")

    with pytest.raises(ValueError):
        doc.redo(validate=reject)

    assert state(doc) == before


def test_validator_cannot_modify_snapshot(doc):
    doc.edit(change_program(41))

    before = state(doc)

    def modify(candidate):
        candidate.write_bytes(b"invalid")

    with pytest.raises(RuntimeError):
        doc.undo(validate=modify)

    assert state(doc) == before


@pytest.mark.parametrize(
    "operation",
    ["edit", "undo", "redo"],
)
def test_atomic_failure_preserves_state(doc, operation):
    doc.edit(change_program(41))

    if operation == "redo":
        doc.undo()

    before = state(doc)

    with patch(
        "midi_studio.midi.working_copy._atomic_write",
        side_effect=OSError("Simulated write failure"),
    ):
        with pytest.raises(OSError):
            if operation == "edit":
                doc.edit(change_program(42))
            else:
                getattr(doc, operation)()

    assert state(doc) == before


def test_save_preserves_history(doc):
    original = content(doc)

    doc.edit(change_program(71))

    saved = content(doc)

    assert doc.save(
        doc.plan_save(),
        overwrite=True,
    )

    assert not doc.dirty
    assert doc.can_undo

    doc.undo()

    assert content(doc) == original
    assert doc.dirty

    doc.redo()

    assert content(doc) == saved
    assert not doc.dirty


def test_undo_returns_to_saved_checkpoint(doc):
    doc.edit(change_program(41))

    doc.save(
        doc.plan_save(),
        overwrite=True,
    )

    saved = content(doc)

    doc.edit(change_program(42))

    assert doc.dirty

    doc.undo()

    assert not doc.dirty
    assert content(doc) == saved


def test_stale_save_plan_after_undo(doc):
    doc.edit(change_program(41))

    plan = doc.plan_save()

    doc.undo()

    with pytest.raises(RuntimeError):
        doc.save(plan, overwrite=True)


def test_revert_clears_history(doc):
    original = content(doc)

    doc.edit(change_program(41))
    doc.edit(change_program(42))
    doc.undo()

    assert doc.revert()

    assert content(doc) == original

    assert not doc.can_undo
    assert not doc.can_redo

    assert doc.history_bytes == 0
    assert not doc.dirty


def test_clean_revert_clears_history(doc):
    doc.edit(change_program(41))

    doc.save(
        doc.plan_save(),
        overwrite=True,
    )

    revision = doc.revision

    assert not doc.revert()

    assert not doc.can_undo
    assert not doc.can_redo

    assert doc.revision == revision


def test_failed_revert_preserves_history(doc):
    doc.edit(change_program(41))

    before = state(doc)

    def reject(candidate):
        raise ValueError("Rejected")

    with pytest.raises(ValueError):
        doc.revert(validate=reject)

    assert state(doc) == before


def test_original_source_preserved(doc, source):
    original = source.read_bytes()

    doc.edit(change_program(41))
    doc.undo()
    doc.redo()

    assert source.read_bytes() == original


def test_transaction_count_limit(source):
    with WorkingMidi(
        source,
        history_limit=2,
    ) as doc:
        doc.edit(change_program(41))
        earliest_retained = content(doc)

        doc.edit(change_program(42))
        doc.edit(change_program(43))

        assert doc.undo_depth == 2

        assert doc.undo()
        assert doc.undo()

        assert not doc.undo()

        assert content(doc) == earliest_retained


def test_history_byte_limit(source):
    size = len(source.read_bytes())

    with WorkingMidi(
        source,
        history_bytes=size * 2,
    ) as doc:
        for program in range(41, 50):
            doc.edit(change_program(program))

            assert doc.history_bytes <= size * 2

        assert doc.undo_depth == 2


def test_oversized_history_entry(source):
    with WorkingMidi(
        source,
        history_bytes=1,
    ) as doc:
        assert doc.edit(change_program(71))

        assert doc.dirty
        assert not doc.can_undo
        assert doc.history_bytes == 0


def test_history_disabled(source):
    with WorkingMidi(
        source,
        history_limit=0,
    ) as doc:
        assert doc.edit(change_program(71))

        assert not doc.can_undo
        assert not doc.can_redo


def test_budget_enforced_across_undo_redo(source):
    size = len(source.read_bytes())

    with WorkingMidi(
        source,
        history_bytes=size * 3,
    ) as doc:
        for program in (41, 42, 43):
            doc.edit(change_program(program))

        for _ in range(3):
            assert doc.undo()
            assert doc.history_bytes <= size * 3

        for _ in range(3):
            assert doc.redo()
            assert doc.history_bytes <= size * 3


def test_documents_have_independent_histories(source):
    with WorkingMidi(source) as first:
        with WorkingMidi(source) as second:
            first.edit(change_program(41))

            assert first.can_undo
            assert not second.can_undo

            assert not second.dirty


def test_close_releases_history(doc):
    doc.edit(change_program(41))

    doc.close()

    assert doc.history_bytes == 0
    assert not doc.can_undo
    assert not doc.can_redo

    with pytest.raises(RuntimeError):
        doc.undo()

    with pytest.raises(RuntimeError):
        doc.redo()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"history_limit": -1},
        {"history_bytes": -1},
        {"history_limit": 1.5},
        {"history_bytes": False},
    ],
)
def test_invalid_history_limits(source, kwargs):
    with pytest.raises(ValueError):
        WorkingMidi(source, **kwargs)
