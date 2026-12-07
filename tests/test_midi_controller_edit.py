from dataclasses import replace

import mido
import pytest

from midi_studio.midi.inspection.inventory import (
    inspect_midi,
    iter_events,
)

from midi_studio.midi.inspection.controller_edit import (
    EDITABLE_CONTROLLERS,
    plan_controller_edit,
    expected_controller_inventory,
    apply_controller_edit,
)

from midi_studio.midi.working_copy import (
    WorkingMidi,
)


def specimen(controller=11):

    midi = mido.MidiFile(
        type=1,
        ticks_per_beat=480,
    )

    conductor = midi.add_track()

    conductor.extend([
        mido.MetaMessage(
            "set_tempo", tempo=500000
        ),
        mido.MetaMessage(
            "end_of_track", time=1920
        ),
    ])

    instrument = midi.add_track()

    instrument.extend([
        mido.MetaMessage(
            "midi_port", port=0
        ),
        mido.Message(
            "program_change",
            channel=2,
            program=40,
        ),
        mido.Message(
            "note_on",
            channel=2,
            note=60,
            velocity=80,
        ),
        mido.Message(
            "control_change",
            channel=2,
            control=controller,
            value=90,
            time=240,
        ),
        mido.Message(
            "note_off",
            channel=2,
            note=60,
            time=240,
        ),
        mido.MetaMessage(
            "end_of_track",
            time=1440,
        ),
    ])

    return midi


def target_event(midi):

    return next(
        event
        for event in iter_events(
            inspect_midi(midi)
        )
        if event.message_type == "control_change"
    )


@pytest.mark.parametrize(
    "controller", tuple(EDITABLE_CONTROLLERS)
)
@pytest.mark.parametrize(
    "value", (0, 64, 127)
)
def test_exact_controller_modification(
    controller, value
):

    midi = specimen(controller)

    before = inspect_midi(midi)

    target = target_event(midi)

    plan = plan_controller_edit(
        midi, target, value
    )

    assert inspect_midi(midi) == before

    assert plan.changed
    assert plan.controller == controller

    assert apply_controller_edit(midi, plan)

    after = inspect_midi(midi)

    assert after == (
        expected_controller_inventory(plan)
    )

    differences = [
        (old, new)
        for old, new in zip(
            iter_events(before),
            iter_events(after),
        )
        if old != new
    ]

    assert before.event_count == after.event_count

    assert len(differences) == 1

    old, new = differences[0]

    assert old.identity == new.identity
    assert old.absolute_tick == new.absolute_tick
    assert old.delta_ticks == new.delta_ticks
    assert old.channel == new.channel
    assert old.midi_port == new.midi_port
    assert old.value("control") == new.value("control")
    assert new.value("value") == value


@pytest.mark.parametrize(
    "value",
    (-1, 128, 1.5, True, "80", None, float("nan"))
)
def test_invalid_value_rejected(value):

    midi = specimen()

    before = inspect_midi(midi)

    with pytest.raises(ValueError):

        plan_controller_edit(
            midi,
            target_event(midi),
            value,
        )

    assert inspect_midi(midi) == before


@pytest.mark.parametrize(
    "controller", (0, 32, 39, 43, 121, 123)
)
def test_unsupported_controller_rejected(controller):

    midi = specimen(controller)

    with pytest.raises(ValueError):

        plan_controller_edit(
            midi,
            target_event(midi),
            80,
        )


def test_no_change():

    midi = specimen()

    before = inspect_midi(midi)

    plan = plan_controller_edit(
        midi, target_event(midi), 90
    )

    assert not plan.changed

    assert not apply_controller_edit(
        midi, plan
    )

    assert inspect_midi(midi) == before


def test_stale_selected_value():

    midi = specimen()

    target = target_event(midi)

    midi.tracks[1][3].value = 91

    with pytest.raises(RuntimeError):

        plan_controller_edit(
            midi, target, 80
        )


def test_stale_selected_port():

    midi = specimen()

    target = target_event(midi)

    midi.tracks[1][0].port = 1

    with pytest.raises(RuntimeError):

        plan_controller_edit(
            midi, target, 80
        )


def test_stale_selected_tick():

    midi = specimen()

    target = target_event(midi)

    midi.tracks[1][3].time += 1

    with pytest.raises(RuntimeError):

        plan_controller_edit(
            midi, target, 80
        )


def test_obsolete_plan():

    midi = specimen()

    plan = plan_controller_edit(
        midi, target_event(midi), 80
    )

    # Change an unrelated MIDI instruction after
    # the plan was prepared.

    midi.tracks[0][0].tempo = 600000

    before = inspect_midi(midi)

    with pytest.raises(RuntimeError):

        apply_controller_edit(midi, plan)

    assert inspect_midi(midi) == before


def test_wrong_message_type():

    midi = specimen()

    target = inspect_midi(
        midi
    ).tracks[0].events[0]

    with pytest.raises(ValueError):

        plan_controller_edit(
            midi, target, 80
        )


def test_invalid_identity():

    midi = specimen()

    target = replace(
        target_event(midi),
        event_index=-1,
    )

    with pytest.raises(RuntimeError):

        plan_controller_edit(
            midi, target, 80
        )


def test_simultaneous_declarations_remain_distinct():

    midi = specimen()

    track = midi.tracks[1]

    track.insert(
        4,
        track[3].copy(
            time=0,
            value=100,
        ),
    )

    target = target_event(midi)

    plan = plan_controller_edit(
        midi, target, 80
    )

    assert apply_controller_edit(
        midi, plan
    )

    assert track[3].value == 80
    assert track[4].value == 100
    assert track[4].time == 0


def test_cross_track_declarations_remain_distinct():

    midi = specimen()

    second = midi.add_track()

    second.extend([
        mido.MetaMessage(
            "midi_port", port=0
        ),
        mido.Message(
            "control_change",
            channel=2,
            control=11,
            value=100,
            time=240,
        ),
    ])

    target = target_event(midi)

    plan = plan_controller_edit(
        midi, target, 80
    )

    assert apply_controller_edit(
        midi, plan
    )

    assert midi.tracks[1][3].value == 80
    assert second[1].value == 100


def test_format_two_rejected():

    midi = specimen()

    midi.type = 2

    with pytest.raises(ValueError):

        plan_controller_edit(
            midi, target_event(midi), 80
        )


def test_non_ppqn_rejected():

    midi = specimen()

    midi.ticks_per_beat = -24

    with pytest.raises(ValueError):

        plan_controller_edit(
            midi, target_event(midi), 80
        )


def test_modified_plan_revalidated():

    midi = specimen()

    plan = plan_controller_edit(
        midi, target_event(midi), 80
    )

    invalid = replace(
        plan, new_value=128
    )

    before = inspect_midi(midi)

    with pytest.raises(ValueError):

        apply_controller_edit(
            midi, invalid
        )

    assert inspect_midi(midi) == before


def test_working_document_undo_redo(tmp_path):

    source = tmp_path / "source.mid"

    specimen().save(str(source))

    original = source.read_bytes()

    with WorkingMidi(source) as owner:

        midi = mido.MidiFile(
            str(owner.working_path)
        )

        plan = plan_controller_edit(
            midi,
            target_event(midi),
            80,
        )

        before = owner.working_path.read_bytes()

        assert owner.edit(
            lambda candidate: apply_controller_edit(
                candidate, plan
            ),
            label=plan.label,
        )

        assert owner.revision == 1
        assert owner.can_undo

        assert owner.undo_label == (
            "Edit Expression Event"
        )

        changed = owner.working_path.read_bytes()

        assert changed != before

        edited = mido.MidiFile(
            str(owner.working_path)
        )

        assert inspect_midi(edited) == (
            expected_controller_inventory(plan)
        )

        assert owner.undo()

        assert owner.working_path.read_bytes() == before

        assert owner.redo()

        assert owner.working_path.read_bytes() == changed

    assert source.read_bytes() == original


def test_failed_transaction_preserves_history(tmp_path):

    source = tmp_path / "source.mid"

    specimen().save(str(source))

    with WorkingMidi(source) as owner:

        midi = mido.MidiFile(
            str(owner.working_path)
        )

        plan = plan_controller_edit(
            midi,
            target_event(midi),
            80,
        )

        def invalid(candidate):

            candidate.tracks[0][0].tempo = 600000

            apply_controller_edit(
                candidate, plan
            )

        before = owner.working_path.read_bytes()

        with pytest.raises(RuntimeError):

            owner.edit(
                invalid,
                label=plan.label,
            )

        assert owner.revision == 0
        assert not owner.can_undo

        assert owner.working_path.read_bytes() == before
