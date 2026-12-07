"""Deterministic tempo transformation qualification."""

from fractions import Fraction

import mido
import pytest

from midi_studio.midi.working_copy import WorkingMidi

from midi_studio.midi.tempo_edit import (
    MAX_RAMP_POINTS,
    bpm_to_tempo,
    composition_extent,
    tempo_events,
    prevailing_tempo,
    plan_set_tempo,
    plan_scale_tempo,
    plan_tempo_ramp,
    apply_tempo_plan,
    set_passage_tempo,
    scale_passage_tempo,
    ramp_passage_tempo,
)


@pytest.fixture
def midi():
    specimen = mido.MidiFile(
        type=1,
        ticks_per_beat=480,
    )

    conductor = specimen.add_track("Suite")

    conductor.append(
        mido.MetaMessage(
            "time_signature",
            numerator=4,
            denominator=4,
        )
    )

    conductor.append(
        mido.MetaMessage(
            "set_tempo",
            tempo=500000,
        )
    )

    conductor.append(
        mido.MetaMessage(
            "marker",
            text="Second measure",
            time=1920,
        )
    )

    conductor.append(
        mido.MetaMessage(
            "set_tempo",
            tempo=600000,
        )
    )

    conductor.append(
        mido.MetaMessage(
            "key_signature",
            key="Cm",
            time=1920,
        )
    )

    conductor.append(
        mido.MetaMessage(
            "set_tempo",
            tempo=400000,
        )
    )

    conductor.append(
        mido.MetaMessage(
            "end_of_track",
            time=3840,
        )
    )

    for channel in (2, 4):
        track = specimen.add_track(
            f"Instrument {channel + 1}"
        )

        track.append(
            mido.Message(
                "program_change",
                channel=channel,
                program=60,
            )
        )

        track.append(
            mido.Message(
                "control_change",
                channel=channel,
                control=11,
                value=90,
            )
        )

        for index in range(16):
            track.append(
                mido.Message(
                    "note_on",
                    channel=channel,
                    note=60 + index % 7,
                    velocity=80,
                )
            )

            track.append(
                mido.Message(
                    "note_on",
                    channel=channel,
                    note=60 + index % 7,
                    velocity=0,
                    time=480,
                )
            )

        track.append(
            mido.MetaMessage(
                "end_of_track",
                time=0,
            )
        )

    return specimen


def bpm_at(midi, tick):
    return 60000000 / prevailing_tempo(
        tempo_events(midi),
        tick,
    )


def unrelated_events(midi):
    result = []

    for index, track in enumerate(midi.tracks):
        tick = 0

        for message in track:
            tick += message.time

            if message.type == "set_tempo":
                continue

            fields = message.dict()
            fields.pop("time")

            result.append(
                (index, tick, fields)
            )

    return result


def all_events(midi):
    return [
        [message.dict() for message in track]
        for track in midi.tracks
    ]


def test_original_tempo_map(midi):
    assert bpm_at(midi, 0) == 120

    assert bpm_at(midi, 1920) == 100

    assert bpm_at(midi, 3840) == 150


def test_set_tempo(midi):
    assert set_passage_tempo(
        midi,
        480,
        2400,
        80,
    )

    assert bpm_at(midi, 479) == 120
    assert bpm_at(midi, 480) == 80
    assert bpm_at(midi, 1920) == 80
    assert bpm_at(midi, 2399) == 80
    assert bpm_at(midi, 2400) == 100
    assert bpm_at(midi, 3840) == 150


def test_set_tempo_preserves_unrelated_events(midi):
    before = unrelated_events(midi)

    set_passage_tempo(
        midi, 480, 2400, 80
    )

    assert unrelated_events(midi) == before


def test_set_tempo_restores_exact_boundary(midi):
    set_passage_tempo(
        midi, 480, 1920, 80
    )

    assert bpm_at(midi, 1919) == 80

    assert bpm_at(midi, 1920) == 100


def test_scale_preserves_tempo_relationships(midi):
    assert scale_passage_tempo(
        midi,
        480,
        4800,
        0.8,
    )

    assert bpm_at(midi, 0) == 120

    assert bpm_at(midi, 480) == pytest.approx(96)

    assert bpm_at(midi, 1920) == pytest.approx(80)

    assert bpm_at(midi, 3840) == pytest.approx(120)

    assert bpm_at(midi, 4800) == 150


def test_scale_preserves_unrelated_events(midi):
    before = unrelated_events(midi)

    scale_passage_tempo(
        midi, 480, 4800, 1.25
    )

    assert unrelated_events(midi) == before


def test_ritardando(midi):
    assert ramp_passage_tempo(
        midi,
        480,
        2400,
        120,
        80,
    )

    assert bpm_at(midi, 480) == 120

    assert bpm_at(midi, 1440) == pytest.approx(
        100,
        abs=2,
    )

    assert bpm_at(midi, 2399) == 80

    assert bpm_at(midi, 2400) == 100


def test_accelerando(midi):
    ramp_passage_tempo(
        midi,
        480,
        2400,
        80,
        160,
    )

    values = [
        event.bpm
        for event in tempo_events(midi)
        if 480 <= event.tick < 2400
    ]

    assert values[0] == 80
    assert values[-1] == 160

    assert values == sorted(values)


def test_ramp_preserves_unrelated_events(midi):
    before = unrelated_events(midi)

    ramp_passage_tempo(
        midi,
        480,
        2400,
        120,
        60,
    )

    assert unrelated_events(midi) == before


def test_ramp_bounded_event_count(midi):
    plan = plan_tempo_ramp(
        midi,
        0,
        7680,
        120,
        60,
    )

    points = [
        event
        for event in plan.proposed_events
        if 0 <= event.tick < 7680
    ]

    assert len(points) <= MAX_RAMP_POINTS


def test_long_ramp_bounded(midi):
    midi.tracks[0][-1].time += 1000000

    extent = composition_extent(midi)

    plan = plan_tempo_ramp(
        midi,
        0,
        extent,
        120,
        60,
    )

    assert len(
        plan.proposed_events
    ) <= MAX_RAMP_POINTS


def test_preview_does_not_mutate(midi):
    before = all_events(midi)

    plan_set_tempo(midi, 480, 2400, 80)

    plan_scale_tempo(midi, 480, 2400, 0.8)

    plan_tempo_ramp(
        midi, 480, 2400, 120, 60
    )

    assert all_events(midi) == before


def test_stale_tempo_plan_rejected(midi):
    plan = plan_set_tempo(
        midi, 480, 2400, 80
    )

    set_passage_tempo(
        midi, 480, 1000, 90
    )

    before = all_events(midi)

    with pytest.raises(RuntimeError):
        apply_tempo_plan(midi, plan)

    assert all_events(midi) == before


def test_set_tempo_noop(midi):
    before = all_events(midi)

    assert not set_passage_tempo(
        midi, 480, 1000, 120
    )

    assert all_events(midi) == before


def test_scale_noop(midi):
    before = all_events(midi)

    assert not scale_passage_tempo(
        midi, 480, 2400, 1.0
    )

    assert all_events(midi) == before


def test_constant_ramp_noop(midi):
    before = all_events(midi)

    assert not ramp_passage_tempo(
        midi,
        480,
        1000,
        120,
        120,
    )

    assert all_events(midi) == before


def test_fractional_selection(midi):
    plan = plan_set_tempo(
        midi,
        Fraction(961, 2),
        Fraction(2401, 2),
        80,
    )

    assert plan.start_tick == 481
    assert plan.end_tick == 1201

    apply_tempo_plan(midi, plan)

    assert bpm_at(midi, 480) == 120
    assert bpm_at(midi, 481) == 80
    assert bpm_at(midi, 1200) == 80
    assert bpm_at(midi, 1201) == 120


def test_full_composition_tempo(midi):
    extent = composition_extent(midi)

    set_passage_tempo(
        midi, 0, extent, 90
    )

    assert bpm_at(midi, 0) == pytest.approx(
        90, abs=0.001
    )

    assert bpm_at(
        midi, extent - 1
    ) == pytest.approx(
        90, abs=0.001
    )

    assert composition_extent(midi) == extent


def test_type_zero_supported():
    midi = mido.MidiFile(
        type=0,
        ticks_per_beat=480,
    )

    track = midi.add_track()

    track.append(
        mido.Message(
            "note_on",
            note=60,
            velocity=80,
        )
    )

    track.append(
        mido.Message(
            "note_off",
            note=60,
            time=1920,
        )
    )

    before = unrelated_events(midi)

    set_passage_tempo(
        midi, 0, 960, 80
    )

    assert bpm_at(midi, 0) == 80

    assert bpm_at(midi, 960) == 120

    assert unrelated_events(midi) == before


def test_tempo_events_outside_conductor(midi):
    midi.tracks[1].insert(
        0,
        mido.MetaMessage(
            "set_tempo",
            tempo=750000,
            time=0,
        ),
    )

    assert bpm_at(midi, 0) == 80

    set_passage_tempo(
        midi, 0, 960, 100
    )

    assert bpm_at(midi, 0) == 100

    assert bpm_at(midi, 960) == 80


@pytest.mark.parametrize(
    "bpm",
    [0, -20, 401, 19, float("nan"), float("inf")],
)
def test_invalid_tempo(bpm):
    with pytest.raises(ValueError):
        bpm_to_tempo(bpm)


@pytest.mark.parametrize(
    "start,end",
    [
        (-1, 100),
        (100, 100),
        (100, 50),
        (0, 100000),
        (float("nan"), 100),
    ],
)
def test_invalid_selection(midi, start, end):
    before = all_events(midi)

    with pytest.raises(ValueError):
        set_passage_tempo(
            midi, start, end, 80
        )

    assert all_events(midi) == before


@pytest.mark.parametrize(
    "factor",
    [0, -1, float("inf"), float("nan"), 10],
)
def test_invalid_scale(midi, factor):
    before = all_events(midi)

    with pytest.raises(ValueError):
        scale_passage_tempo(
            midi, 480, 2400, factor
        )

    assert all_events(midi) == before


def test_type_two_rejected(midi):
    midi.type = 2

    with pytest.raises(ValueError):
        set_passage_tempo(
            midi, 480, 2400, 80
        )


def test_short_ramp_rejected(midi):
    with pytest.raises(ValueError):
        ramp_passage_tempo(
            midi, 480, 481, 120, 60
        )


def test_shared_working_history(midi, tmp_path):
    path = tmp_path / "tempo-specimen.mid"

    midi.save(path)

    original = path.read_bytes()

    with WorkingMidi(path) as owner:
        assert owner.edit(
            lambda candidate: set_passage_tempo(
                candidate, 480, 2400, 80
            ),
            label="Set Tempo",
        )

        first = owner.working_path.read_bytes()

        assert owner.edit(
            lambda candidate: ramp_passage_tempo(
                candidate, 2400, 3840, 100, 60
            ),
            label="Tempo Ramp",
        )

        second = owner.working_path.read_bytes()

        assert owner.undo_label == "Tempo Ramp"

        assert owner.undo()

        assert owner.working_path.read_bytes() == first

        assert owner.undo_label == "Set Tempo"

        assert owner.undo()

        assert owner.working_path.read_bytes() == original

        assert not owner.dirty

        assert owner.redo()

        assert owner.redo()

        assert owner.working_path.read_bytes() == second

        assert owner.dirty

        assert path.read_bytes() == original


def test_working_history_noop(midi, tmp_path):
    path = tmp_path / "noop-tempo.mid"

    midi.save(path)

    with WorkingMidi(path) as owner:
        assert not owner.edit(
            lambda candidate: set_passage_tempo(
                candidate, 480, 1000, 120
            ),
            label="Set Tempo",
        )

        assert owner.undo_depth == 0
        assert owner.revision == 0
        assert not owner.dirty


def test_working_history_rejected_tempo(
    midi, tmp_path
):
    path = tmp_path / "rejected-tempo.mid"

    midi.save(path)

    with WorkingMidi(path) as owner:
        before = owner.working_path.read_bytes()

        with pytest.raises(ValueError):
            owner.edit(
                lambda candidate: set_passage_tempo(
                    candidate, 480, 2400, -80
                ),
                label="Set Tempo",
            )

        assert owner.working_path.read_bytes() == before

        assert owner.undo_depth == 0
        assert owner.revision == 0
        assert not owner.dirty
