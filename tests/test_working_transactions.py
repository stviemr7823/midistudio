"""Mixed musical transactions and checkpoint qualification.

Synthetic MIDI specimens only. No project compositions
are opened or modified.
"""

from unittest.mock import patch

import mido
import pytest

from midi_studio.midi.working_copy import WorkingMidi


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "transaction-specimen.mid"

    midi = mido.MidiFile(
        type=1,
        ticks_per_beat=480,
    )

    conductor = midi.add_track("Conductor")

    conductor.append(mido.MetaMessage(
        "time_signature",
        numerator=4,
        denominator=4,
    ))

    conductor.append(mido.MetaMessage(
        "key_signature",
        key="Cm",
    ))

    conductor.append(mido.MetaMessage(
        "set_tempo",
        tempo=500000,
    ))

    conductor.append(mido.MetaMessage(
        "copyright",
        text="Synthetic qualification specimen",
    ))

    conductor.append(mido.MetaMessage(
        "marker",
        text="End of opening phrase",
        time=1920,
    ))

    for channel, program in ((2, 60), (4, 48)):
        track = midi.add_track(
            f"Instrument {channel + 1}"
        )

        track.append(mido.Message(
            "program_change",
            channel=channel,
            program=program,
        ))

        track.append(mido.Message(
            "control_change",
            channel=channel,
            control=7,
            value=100,
        ))

        track.append(mido.Message(
            "control_change",
            channel=channel,
            control=64,
            value=0,
        ))

        track.append(mido.Message(
            "pitchwheel",
            channel=channel,
            pitch=0,
        ))

        track.append(mido.Message(
            "sysex",
            data=(125, 1, 2, 3),
        ))

        for index in range(8):
            pitch = 60 + index

            track.append(mido.Message(
                "note_on",
                channel=channel,
                note=pitch,
                velocity=80,
                time=120,
            ))

            track.append(mido.Message(
                "note_on",
                channel=channel,
                note=pitch,
                velocity=0,
                time=120,
            ))

    midi.save(str(path))

    return path


@pytest.fixture
def doc(source):
    with WorkingMidi(source) as document:
        yield document


def content(doc):
    return doc.working_path.read_bytes()


def state(doc):
    return (
        content(doc),
        doc.source_path,
        doc.revision,
        doc.fingerprint,
        doc.dirty,
        doc.undo_depth,
        doc.redo_depth,
        doc.undo_label,
        doc.redo_label,
        doc.history_bytes,
    )


def read_midi(doc):
    return mido.MidiFile(
        str(doc.working_path)
    )


def events(midi):
    """Absolute-tick event inventory.

    Delta times are converted to absolute musical
    positions so unrelated timing changes are detected.
    """

    result = []

    for index, track in enumerate(midi.tracks):
        tick = 0

        for message in track:
            tick += message.time

            fields = message.dict()
            fields.pop("time", None)

            result.append(
                (index, tick, fields)
            )

    return result


def change_instrument(midi):
    for track in midi.tracks:
        for message in track:
            if (
                message.type == "program_change"
                and message.channel == 2
            ):
                message.program = 61


def change_metadata(midi):
    midi.tracks[0].insert(
        1,
        mido.MetaMessage(
            "text",
            text=(
                "A substantially expanded "
                "composition description. " * 8
            ),
            time=0,
        ),
    )


def insert_tempo(midi):
    track = midi.tracks[0]

    # Split the marker's existing delta time.
    # Its absolute musical position remains unchanged.

    for index, message in enumerate(track):
        if message.type == "marker":
            assert message.time == 1920

            message.time -= 960

            track.insert(
                index,
                mido.MetaMessage(
                    "set_tempo",
                    tempo=625000,
                    time=960,
                ),
            )

            return

    raise AssertionError("Marker missing")


def adjust_velocity(midi):
    for track in midi.tracks:
        for message in track:
            if (
                message.type == "note_on"
                and message.channel == 2
                and message.velocity > 0
            ):
                message.velocity = 96


def insert_expression(midi):
    midi.tracks[1].insert(
        1,
        mido.Message(
            "control_change",
            channel=2,
            control=11,
            value=90,
            time=0,
        ),
    )


TRANSFORMS = (
    ("Change Instrument", change_instrument),
    ("Change Metadata", change_metadata),
    ("Insert Tempo", insert_tempo),
    ("Adjust Velocity", adjust_velocity),
    ("Insert Expression", insert_expression),
)


def apply_sequence(doc):
    snapshots = [content(doc)]

    for label, transform in TRANSFORMS:
        assert doc.edit(
            transform,
            label=label,
        )

        snapshots.append(content(doc))

    return snapshots


def test_mixed_transaction_round_trip(doc):
    snapshots = apply_sequence(doc)

    assert doc.undo_depth == 5

    for index in range(4, -1, -1):
        assert doc.undo_label == (
            TRANSFORMS[index][0]
        )

        assert doc.undo()

        assert content(doc) == snapshots[index]

    assert not doc.dirty
    assert not doc.can_undo
    assert doc.redo_depth == 5

    for index in range(5):
        assert doc.redo_label == (
            TRANSFORMS[index][0]
        )

        assert doc.redo()

        assert content(doc) == snapshots[index + 1]

    assert doc.dirty
    assert not doc.can_redo
    assert doc.revision == 15


def test_variable_sized_snapshots(doc):
    snapshots = apply_sequence(doc)

    sizes = [
        len(snapshot)
        for snapshot in snapshots
    ]

    assert len(set(sizes)) >= 4

    assert sizes[2] > sizes[1]
    assert sizes[3] > sizes[2]
    assert sizes[5] > sizes[4]

    assert doc.history_bytes == sum(
        sizes[:-1]
    )

    assert doc.undo()

    assert doc.history_bytes == (
        sum(sizes[:-2]) + sizes[-1]
    )


def test_tempo_preserves_other_events(doc):
    before = events(read_midi(doc))

    assert doc.edit(
        insert_tempo,
        label="Insert Tempo",
    )

    after = events(read_midi(doc))

    inserted = (
        0,
        960,
        {
            "type": "set_tempo",
            "tempo": 625000,
        },
    )

    assert after.count(inserted) == 1

    after.remove(inserted)

    assert after == before


def test_velocity_preserves_other_events(doc):
    before = events(read_midi(doc))

    assert doc.edit(
        adjust_velocity,
        label="Adjust Velocity",
    )

    after = events(read_midi(doc))

    expected = []

    changed = 0

    for index, tick, fields in before:
        fields = dict(fields)

        if (
            fields["type"] == "note_on"
            and fields.get("channel") == 2
            and fields["velocity"] > 0
        ):
            fields["velocity"] = 96
            changed += 1

        expected.append(
            (index, tick, fields)
        )

    assert changed == 8
    assert after == expected


def test_velocity_zero_note_offs_preserved(doc):
    doc.edit(adjust_velocity)

    note_offs = [
        entry
        for entry in events(read_midi(doc))
        if entry[2]["type"] == "note_on"
        and entry[2]["velocity"] == 0
    ]

    assert len(note_offs) == 16


def test_expression_preserves_other_events(doc):
    before = events(read_midi(doc))

    doc.edit(insert_expression)

    after = events(read_midi(doc))

    inserted = (
        1,
        0,
        {
            "type": "control_change",
            "channel": 2,
            "control": 11,
            "value": 90,
        },
    )

    assert after.count(inserted) == 1

    after.remove(inserted)

    assert after == before


def test_save_as_checkpoint(doc, source, tmp_path):
    original = source.read_bytes()

    doc.edit(
        change_metadata,
        label="Metadata",
    )

    saved = content(doc)

    destination = tmp_path / "saved-as.mid"

    assert doc.save(
        doc.plan_save(destination)
    )

    assert doc.source_path == destination
    assert doc.initial_source_path == source

    assert destination.read_bytes() == saved
    assert source.read_bytes() == original

    assert not doc.dirty
    assert doc.can_undo

    assert doc.undo()

    assert content(doc) == original
    assert doc.dirty

    assert doc.redo()

    assert content(doc) == saved
    assert not doc.dirty

    # Editing after Save As must not alter
    # either external MIDI file.

    doc.edit(adjust_velocity)

    assert source.read_bytes() == original
    assert destination.read_bytes() == saved

    assert doc.revert()

    assert content(doc) == saved
    assert not doc.dirty
    assert not doc.can_undo
    assert not doc.can_redo


def test_multiple_saved_checkpoints(
    doc, source, tmp_path
):
    original = source.read_bytes()

    doc.edit(change_instrument)

    first = content(doc)

    path_a = tmp_path / "checkpoint-a.mid"

    doc.save(
        doc.plan_save(path_a)
    )

    doc.edit(change_metadata)

    second = content(doc)

    path_b = tmp_path / "checkpoint-b.mid"

    doc.save(
        doc.plan_save(path_b)
    )

    assert doc.source_path == path_b

    assert doc.undo()

    assert content(doc) == first
    assert doc.dirty

    assert doc.revert()

    assert content(doc) == second
    assert not doc.dirty

    assert path_a.read_bytes() == first
    assert path_b.read_bytes() == second
    assert source.read_bytes() == original


def test_save_as_failure_preserves_history(
    doc, tmp_path
):
    doc.edit(change_instrument)

    before = state(doc)

    destination = tmp_path / "existing.mid"

    destination.write_bytes(b"protected")

    with pytest.raises(FileExistsError):
        doc.save(
            doc.plan_save(destination)
        )

    assert state(doc) == before

    assert destination.read_bytes() == (
        b"protected"
    )


def test_save_as_publication_failure(
    doc, tmp_path
):
    doc.edit(change_metadata)

    before = state(doc)

    destination = tmp_path / "failed-save.mid"

    plan = doc.plan_save(destination)

    with patch(
        "midi_studio.midi.working_copy.os.link",
        side_effect=OSError("Publication failure"),
    ):
        with pytest.raises(OSError):
            doc.save(plan)

    assert state(doc) == before

    assert not destination.exists()


def test_external_change_does_not_replace_checkpoint(
    doc, source
):
    original = content(doc)

    doc.edit(change_instrument)

    external = mido.MidiFile(str(source))

    external.tracks[0].insert(
        0,
        mido.MetaMessage(
            "text",
            text="External writer",
        ),
    )

    external.save(str(source))

    external_content = source.read_bytes()

    assert external_content != original

    assert doc.plan_save().externally_changed

    assert doc.revert()

    assert content(doc) == original

    assert source.read_bytes() == external_content


@pytest.mark.parametrize(
    "replacement",
    ["invalid", "valid"],
)
def test_edit_validator_cannot_modify_candidate(
    doc, replacement
):
    doc.edit(change_instrument)
    doc.undo()

    before = state(doc)

    def validator(candidate):
        if replacement == "invalid":
            candidate.write_bytes(b"not a MIDI file")

        else:
            midi = mido.MidiFile(str(candidate))

            midi.tracks[0].insert(
                0,
                mido.MetaMessage(
                    "text",
                    text="Unauthorized validator edit",
                ),
            )

            midi.save(str(candidate))

    with pytest.raises(
        RuntimeError,
        match="validator modified candidate",
    ):
        doc.edit(
            change_metadata,
            validate=validator,
        )

    assert state(doc) == before


def test_revert_validator_cannot_modify_candidate(doc):
    doc.edit(change_metadata)

    before = state(doc)

    def validator(candidate):
        candidate.write_bytes(b"invalid")

    with pytest.raises(
        RuntimeError,
        match="validator modified candidate",
    ):
        doc.revert(validate=validator)

    assert state(doc) == before


def test_revert_publication_failure(doc):
    doc.edit(change_instrument)
    doc.edit(change_metadata)
    doc.undo()

    before = state(doc)

    with patch(
        "midi_studio.midi.working_copy._atomic_write",
        side_effect=OSError("Publication failure"),
    ):
        with pytest.raises(OSError):
            doc.revert()

    assert state(doc) == before


def test_noop_after_mixed_undo_preserves_redo(doc):
    apply_sequence(doc)

    doc.undo()
    doc.undo()

    before = state(doc)

    assert not doc.edit(
        lambda midi: None,
        label="No operation",
    )

    assert state(doc) == before


def test_branch_after_mixed_undo(doc):
    snapshots = apply_sequence(doc)

    doc.undo()
    doc.undo()

    assert content(doc) == snapshots[3]

    assert doc.redo_depth == 2

    def branch(midi):
        midi.tracks[0].insert(
            0,
            mido.MetaMessage(
                "text",
                text="Alternative musical direction",
            ),
        )

    assert doc.edit(
        branch,
        label="Alternative edit",
    )

    assert not doc.can_redo

    assert doc.undo()

    assert content(doc) == snapshots[3]


def test_snapshot_survives_history_and_close(
    source, tmp_path
):
    directory = tmp_path / "snapshot"

    directory.mkdir()

    with WorkingMidi(source) as doc:
        doc.edit(change_instrument)

        snapshot_content = content(doc)

        exported = doc.snapshot(directory)

        doc.edit(change_metadata)
        doc.undo()
        doc.undo()

        assert exported.read_bytes() == (
            snapshot_content
        )

    assert exported.read_bytes() == (
        snapshot_content
    )


def test_variable_size_budget_eviction(source):
    original = source.read_bytes()

    budget = len(original) * 3

    with WorkingMidi(
        source,
        history_limit=64,
        history_bytes=budget,
    ) as doc:
        snapshots = [content(doc)]

        for index in range(20):
            def expand(midi):
                midi.tracks[0].insert(
                    0,
                    mido.MetaMessage(
                        "text",
                        text=f"{index}: " + "x" * 100,
                    ),
                )

            assert doc.edit(
                expand,
                label=f"Expansion {index}",
            )

            snapshots.append(content(doc))

            assert doc.history_bytes <= budget

        assert doc.undo_depth < 20

        expected_index = len(snapshots) - 1

        while doc.can_undo:
            assert doc.undo()

            expected_index -= 1

            assert content(doc) == (
                snapshots[expected_index]
            )

            assert doc.history_bytes <= budget

        while doc.can_redo:
            assert doc.redo()

            expected_index += 1

            assert content(doc) == (
                snapshots[expected_index]
            )

            assert doc.history_bytes <= budget


def test_oversized_snapshot_clears_old_history(source):
    budget = len(source.read_bytes()) * 4

    with WorkingMidi(
        source,
        history_bytes=budget,
    ) as doc:
        doc.edit(change_instrument)

        assert doc.can_undo

        def grow(midi):
            midi.tracks[0].insert(
                0,
                mido.MetaMessage(
                    "text",
                    text="x" * (budget * 2),
                ),
            )

        doc.edit(grow)

        assert len(content(doc)) > budget

        # This edit's preceding snapshot is
        # too large to retain. Older snapshots
        # must not allow Undo to skip over it.

        assert doc.edit(adjust_velocity)

        assert not doc.can_undo
        assert not doc.can_redo

        assert doc.history_bytes == 0


def test_oversized_redo_eviction(source):
    budget = len(source.read_bytes()) * 2

    with WorkingMidi(
        source,
        history_bytes=budget,
    ) as doc:
        original = content(doc)

        def grow(midi):
            midi.tracks[0].insert(
                0,
                mido.MetaMessage(
                    "text",
                    text="x" * (budget * 2),
                ),
            )

        assert doc.edit(grow)

        assert doc.can_undo

        assert doc.undo()

        assert content(doc) == original
        assert not doc.dirty

        assert doc.history_bytes <= budget

        # The oversized subsequent state cannot
        # be retained within the history budget.

        assert not doc.can_redo


def test_alternating_mixed_transactions(doc):
    snapshots = apply_sequence(doc)

    index = 5
    revision = doc.revision

    operations = (
        "undo", "undo", "redo",
        "undo", "undo", "undo",
        "redo", "redo", "undo",
        "redo", "redo", "redo",
    )

    for operation in operations:
        assert getattr(doc, operation)()

        index += (
            -1 if operation == "undo"
            else 1
        )

        revision += 1

        assert content(doc) == snapshots[index]
        assert doc.revision == revision

        assert doc.dirty == (index != 0)

        assert doc.undo_depth == index
        assert doc.redo_depth == 5 - index
