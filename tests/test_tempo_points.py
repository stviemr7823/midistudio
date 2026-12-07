"""Explicit tempo point editing qualification."""

from dataclasses import replace

import mido
import pytest

from midi_studio.midi.working_copy import WorkingMidi

from midi_studio.midi.tempo_edit import (
    tempo_events,
    prevailing_tempo,
    composition_extent,
)

from midi_studio.midi.tempo_points import (
    explicit_tempo_points,
    plan_insert_tempo_point,
    plan_move_tempo_point,
    plan_delete_tempo_point,
    apply_tempo_point_plan,
)


def specimen():
    midi = mido.MidiFile(
        type=1,
        ticks_per_beat=480,
    )

    conductor = midi.add_track("Conductor")

    conductor.extend([
        mido.MetaMessage(
            "set_tempo",
            tempo=500000,
        ),
        mido.MetaMessage(
            "set_tempo",
            tempo=600000,
            time=1920,
        ),
        mido.MetaMessage(
            "marker",
            text="Third measure",
            time=1920,
        ),
        mido.MetaMessage(
            "set_tempo",
            tempo=400000,
        ),
        mido.MetaMessage(
            "end_of_track",
            time=0,
        ),
    ])

    notes = midi.add_track("Violin")

    for index in range(16):
        pitch = 60 + index % 7

        notes.extend([
            mido.Message(
                "note_on",
                channel=2,
                note=pitch,
                velocity=80,
            ),
            mido.Message(
                "note_off",
                channel=2,
                note=pitch,
                time=480,
            ),
        ])

    notes.append(
        mido.MetaMessage(
            "end_of_track"
        )
    )

    return midi


@pytest.fixture
def midi():
    return specimen()


def snapshot(midi):
    return [
        [
            message.dict()
            for message in track
        ]
        for track in midi.tracks
    ]


def unrelated(midi):
    result = []

    for track_index, track in enumerate(midi.tracks):
        tick = 0

        for message in track:
            tick += message.time

            if message.type in (
                "set_tempo",
                "end_of_track",
            ):
                continue

            result.append((
                track_index,
                tick,
                message.copy(time=0),
            ))

    return result


def bpm_at(midi, tick):
    return 60000000 / prevailing_tempo(
        tempo_events(midi), tick
    )


def test_explicit_event_identity(midi):
    points = explicit_tempo_points(midi)

    assert len(points) == 3

    assert [
        (point.track, point.index, point.tick)
        for point in points
    ] == [
        (0, 1, 0),
        (0, 2, 1920),
        (0, 4, 3840),
    ]


def test_implicit_default_is_not_explicit():
    midi = mido.MidiFile(
        type=0,
        ticks_per_beat=480,
    )

    track = midi.add_track()

    track.append(
        mido.MetaMessage(
            "end_of_track",
            time=1920,
        )
    )

    assert explicit_tempo_points(midi) == ()

    assert bpm_at(midi, 0) == 120


def test_insert_at_implicit_origin():
    midi = mido.MidiFile(
        type=0,
        ticks_per_beat=480,
    )

    track = midi.add_track()

    track.append(
        mido.MetaMessage(
            "end_of_track",
            time=1920,
        )
    )

    plan = plan_insert_tempo_point(
        midi, 0, 80
    )

    assert apply_tempo_point_plan(midi, plan)

    assert bpm_at(midi, 0) == 80

    assert len(explicit_tempo_points(midi)) == 1


def test_insert_persists_until_next_event(midi):
    plan = plan_insert_tempo_point(
        midi, 480, 80
    )

    assert apply_tempo_point_plan(midi, plan)

    assert bpm_at(midi, 479) == 120
    assert bpm_at(midi, 480) == 80
    assert bpm_at(midi, 1919) == 80
    assert bpm_at(midi, 1920) == 100


def test_change_bpm(midi):
    target = explicit_tempo_points(midi)[1]

    plan = plan_move_tempo_point(
        midi, target, bpm=80
    )

    assert apply_tempo_point_plan(midi, plan)

    assert bpm_at(midi, 1919) == 120
    assert bpm_at(midi, 1920) == 80
    assert bpm_at(midi, 3839) == 80
    assert bpm_at(midi, 3840) == 150


def test_move_position(midi):
    target = explicit_tempo_points(midi)[1]

    plan = plan_move_tempo_point(
        midi, target, tick=2400
    )

    assert apply_tempo_point_plan(midi, plan)

    assert bpm_at(midi, 1920) == 120
    assert bpm_at(midi, 2399) == 120
    assert bpm_at(midi, 2400) == 100
    assert bpm_at(midi, 3840) == 150


def test_move_and_change_bpm(midi):
    target = explicit_tempo_points(midi)[1]

    plan = plan_move_tempo_point(
        midi,
        target,
        tick=2400,
        bpm=80,
    )

    assert apply_tempo_point_plan(midi, plan)

    assert bpm_at(midi, 2399) == 120
    assert bpm_at(midi, 2400) == 80
    assert bpm_at(midi, 3840) == 150


def test_delete_middle_event(midi):
    target = explicit_tempo_points(midi)[1]

    plan = plan_delete_tempo_point(
        midi, target
    )

    assert apply_tempo_point_plan(midi, plan)

    assert bpm_at(midi, 1920) == 120
    assert bpm_at(midi, 3839) == 120
    assert bpm_at(midi, 3840) == 150


def test_delete_initial_event(midi):
    target = explicit_tempo_points(midi)[0]

    plan = plan_delete_tempo_point(
        midi, target
    )

    assert apply_tempo_point_plan(midi, plan)

    assert bpm_at(midi, 0) == 120

    assert not any(
        point.tick == 0
        for point in explicit_tempo_points(midi)
    )


def test_delete_nondefault_initial_tempo(midi):
    midi.tracks[0][1].tempo = 750000

    target = explicit_tempo_points(midi)[0]

    plan = plan_delete_tempo_point(
        midi, target
    )

    apply_tempo_point_plan(midi, plan)

    assert bpm_at(midi, 0) == 120
    assert bpm_at(midi, 1920) == 100


def test_delete_final_point(midi):
    target = explicit_tempo_points(midi)[-1]

    plan = plan_delete_tempo_point(
        midi, target
    )

    apply_tempo_point_plan(midi, plan)

    assert bpm_at(midi, 7679) == 100


def test_noop_move(midi):
    before = snapshot(midi)

    target = explicit_tempo_points(midi)[1]

    plan = plan_move_tempo_point(
        midi, target
    )

    assert not plan.changed

    assert not apply_tempo_point_plan(
        midi, plan
    )

    assert snapshot(midi) == before


def test_planning_is_nonmutating(midi):
    before = snapshot(midi)

    target = explicit_tempo_points(midi)[1]

    plan_move_tempo_point(
        midi, target, bpm=80
    )

    plan_insert_tempo_point(
        midi, 480, 100
    )

    plan_delete_tempo_point(
        midi, target
    )

    assert snapshot(midi) == before


@pytest.mark.parametrize(
    "tick", [0, 1920, 3840]
)
def test_occupied_insert_rejected(midi, tick):
    with pytest.raises(ValueError):
        plan_insert_tempo_point(
            midi, tick, 80
        )


@pytest.mark.parametrize(
    "tick", [0, 3840, 4800]
)
def test_crossing_neighbor_rejected(midi, tick):
    target = explicit_tempo_points(midi)[1]

    with pytest.raises(ValueError):
        plan_move_tempo_point(
            midi,
            target,
            tick=tick,
        )


@pytest.mark.parametrize(
    "tick", [-1, 7680, 9000, float("nan")]
)
def test_invalid_position(midi, tick):
    with pytest.raises(ValueError):
        plan_insert_tempo_point(
            midi, tick, 80
        )


def test_fractional_position_rounding(midi):
    plan = plan_insert_tempo_point(
        midi, 480.6, 80
    )

    assert plan.new_tick == 481


def test_duplicate_tick_is_ambiguous(midi):
    midi.tracks[1].insert(
        0,
        mido.MetaMessage(
            "set_tempo",
            tempo=750000,
        ),
    )

    target = explicit_tempo_points(midi)[0]

    with pytest.raises(ValueError):
        plan_delete_tempo_point(
            midi, target
        )

    with pytest.raises(ValueError):
        plan_move_tempo_point(
            midi, target, bpm=80
        )


def test_unrelated_events_preserved(midi):
    before = unrelated(midi)

    target = explicit_tempo_points(midi)[1]

    apply_tempo_point_plan(
        midi,
        plan_move_tempo_point(
            midi,
            target,
            tick=2500,
            bpm=80,
        ),
    )

    assert unrelated(midi) == before


def test_stale_plan_rejected(midi):
    target = explicit_tempo_points(midi)[1]

    stale = plan_delete_tempo_point(
        midi, target
    )

    apply_tempo_point_plan(
        midi,
        plan_insert_tempo_point(
            midi, 480, 80
        ),
    )

    before = snapshot(midi)

    with pytest.raises(RuntimeError):
        apply_tempo_point_plan(midi, stale)

    assert snapshot(midi) == before


def test_inconsistent_plan_rejected(midi):
    plan = plan_insert_tempo_point(
        midi, 480, 80
    )

    forged = replace(
        plan, new_tick=1920
    )

    before = snapshot(midi)

    with pytest.raises(ValueError):
        apply_tempo_point_plan(midi, forged)

    assert snapshot(midi) == before


def test_short_conductor_track(midi):
    before = composition_extent(midi)

    plan = plan_insert_tempo_point(
        midi, 6000, 80
    )

    assert apply_tempo_point_plan(midi, plan)

    assert midi.tracks[0][-1].type == "end_of_track"

    assert sum(
        message.time
        for message in midi.tracks[0]
    ) == 6000

    assert composition_extent(midi) == before


def test_serialization(midi, tmp_path):
    plan = plan_insert_tempo_point(
        midi, 6000, 80
    )

    apply_tempo_point_plan(midi, plan)

    path = tmp_path / "points.mid"

    midi.save(path)

    restored = mido.MidiFile(path)

    assert tempo_events(restored) == (
        plan.proposed_events
    )

    assert unrelated(restored) == unrelated(midi)

    assert composition_extent(restored) == 7680


def test_move_event_in_nonconductor_track(midi):
    track = midi.tracks[1]

    track.insert(
        0,
        mido.MetaMessage(
            "set_tempo",
            tempo=750000,
        ),
    )

    # Remove the conflicting conductor event.

    del midi.tracks[0][1]

    target = explicit_tempo_points(midi)[0]

    assert target.track == 1

    plan = plan_move_tempo_point(
        midi,
        target,
        tick=480,
    )

    apply_tempo_point_plan(midi, plan)

    assert bpm_at(midi, 0) == 120
    assert bpm_at(midi, 480) == 80

    assert explicit_tempo_points(midi)[0].track == 1


def test_redundant_explicit_event_remains_editable(midi):
    target = explicit_tempo_points(midi)[1]

    midi.tracks[0][target.index].tempo = 500000

    target = explicit_tempo_points(midi)[1]

    plan = plan_delete_tempo_point(
        midi, target
    )

    assert plan.changed

    assert apply_tempo_point_plan(midi, plan)

    assert len(explicit_tempo_points(midi)) == 2


def test_working_history_exact_restoration(
    midi, tmp_path
):
    path = tmp_path / "points.mid"

    midi.save(path)

    original = path.read_bytes()

    with WorkingMidi(path) as owner:
        plan = plan_insert_tempo_point(
            mido.MidiFile(owner.working_path),
            480,
            80,
        )

        assert owner.edit(
            lambda candidate:
                apply_tempo_point_plan(
                    candidate, plan
                ),
            label="Insert Tempo Point",
        )

        edited = owner.working_path.read_bytes()

        assert owner.undo_depth == 1

        assert owner.undo()

        assert owner.working_path.read_bytes() == original

        assert owner.redo()

        assert owner.working_path.read_bytes() == edited

        assert path.read_bytes() == original


def test_working_history_noop(midi, tmp_path):
    path = tmp_path / "points.mid"

    midi.save(path)

    with WorkingMidi(path) as owner:
        candidate = mido.MidiFile(
            owner.working_path
        )

        target = explicit_tempo_points(
            candidate
        )[1]

        plan = plan_move_tempo_point(
            candidate, target
        )

        assert not owner.edit(
            lambda candidate:
                apply_tempo_point_plan(
                    candidate, plan
                ),
            label="Move Tempo Point",
        )

        assert owner.undo_depth == 0

        assert owner.revision == 0

        assert not owner.dirty
