from fractions import Fraction

import numpy as np
import pytest

from midi_studio.midi.measure_map import build_measure_map
from midi_studio.midi.models import NOTE_DTYPE
from midi_studio.ui.performance_geometry import (
    TickViewport,
    build_note_indexes,
    musical_markers,
)


def make_notes(entries):
    notes = np.zeros(len(entries), dtype=NOTE_DTYPE)

    for row, (channel, start, duration) in zip(
        notes, entries
    ):
        row["channel"] = channel
        row["pitch"] = 60
        row["velocity"] = 80
        row["start_tick"] = start
        row["duration_ticks"] = duration

    return notes


def test_viewport_coordinate_roundtrip():
    view = TickViewport(480, 2400, 9600)

    assert view.tick_to_x(480, 800) == 0
    assert view.tick_to_x(2400, 800) == 800

    for tick in (480, 960, 1200, 2400):
        x = view.tick_to_x(tick, 800)
        assert view.x_to_tick(x, 800) == pytest.approx(
            tick
        )


def test_viewport_pan_clamps():
    view = TickViewport(100, 300, 1000)

    assert view.pan(-1000).start == 0
    assert view.pan(1000).end == 1000
    assert view.pan(30).span == view.span


def test_zoom_preserves_pointer_position():
    view = TickViewport(100, 500, 1000)
    anchor = 200

    old_x = view.tick_to_x(anchor, 800)
    zoomed = view.zoom(2, anchor)

    assert zoomed.span == 200
    assert zoomed.tick_to_x(anchor, 800) == \
        pytest.approx(old_x)


def test_zoom_bounds_and_fit():
    view = TickViewport.fit(1000)
    assert view.zoom(0.01, 500) == view
    assert view.zoom(10000, 500, 20).span == 20
    assert TickViewport.fit(0).span == 1


@pytest.mark.parametrize("args", [
    (-1, 100, 200),
    (100, 100, 200),
    (0, 300, 200),
    (0, float("nan"), 200),
])
def test_invalid_viewport(args):
    with pytest.raises(ValueError):
        TickViewport(*args)


def test_changing_meter():
    mm = build_measure_map(
        480, 3600, [
            (0, 3, 4),
            (1440, 6, 8),
        ]
    )

    markers = musical_markers(mm, 0, 3600)

    starts = [
        m.tick for m in markers if m.is_measure
    ]

    assert starts == [0, 1440, 2880]

    second = [
        m.tick for m in markers if m.measure == 2
    ]

    assert second == [
        1440, 1680, 1920, 2160, 2400, 2640
    ]


def test_interrupted_measure():
    mm = build_measure_map(
        480, 2200, [(700, 3, 4)]
    )

    markers = musical_markers(mm, 0, 2200)

    assert [
        m.tick for m in markers if m.is_measure
    ] == [0, 700, 2140]

    assert [
        m.tick for m in markers if m.measure == 1
    ] == [0, 480]


def test_fractional_beat_boundaries():
    mm = build_measure_map(101, 300, [(0, 3, 8)])

    markers = musical_markers(mm, 0, 300)

    assert markers[1].tick == Fraction(101, 2)


def test_marker_visibility():
    mm = build_measure_map(480, 3840)

    markers = musical_markers(mm, 1000, 2000)

    assert [m.tick for m in markers] == [1440, 1920]


def test_empty_document():
    mm = build_measure_map(480, 0)

    assert musical_markers(mm, 0, 1) == ()
    assert build_note_indexes(make_notes([])) == {}


def test_visible_notes_and_channel_isolation():
    notes = make_notes([
        (0, 0, 1000),
        (0, 100, 100),
        (0, 200, 100),
        (1, 200, 100),
        (0, 300, 100),
        (0, 200, 0),
    ])

    indexes = build_note_indexes(notes)

    assert indexes[0].visible_rows(
        200, 300
    ).tolist() == [0, 2, 5]

    assert indexes[1].visible_rows(
        200, 300
    ).tolist() == [3]


def test_unsorted_note_input():
    notes = make_notes([
        (0, 500, 100),
        (0, 0, 1000),
        (0, 200, 100),
    ])

    index = build_note_indexes(notes)[0]

    assert index.visible_rows(
        200, 300
    ).tolist() == [1, 2]


def test_index_arrays_are_read_only():
    index = build_note_indexes(
        make_notes([(0, 0, 100)])
    )[0]

    for array in (
        index.rows,
        index.starts,
        index.ends,
        index.prefix_ends,
    ):
        assert not array.flags.writeable


def test_index_matches_brute_force():
    rng = np.random.default_rng(20261206)

    entries = [
        (
            int(rng.integers(0, 4)),
            int(rng.integers(0, 20000)),
            int(rng.integers(0, 1500)),
        )
        for _ in range(3000)
    ]

    entries.extend([
        (0, 1000, 0),
        (0, 0, 20000),
    ])

    notes = make_notes(entries)
    indexes = build_note_indexes(notes)

    for lower in range(0, 20000, 137):
        upper = lower + 400

        for channel, index in indexes.items():
            expected = {
                i for i, (ch, start, duration)
                in enumerate(entries)
                if ch == channel
                and start < upper
                and (
                    start + duration > lower
                    or (
                        duration == 0
                        and start >= lower
                    )
                )
            }

            actual = set(
                index.visible_rows(lower, upper)
            )

            assert actual == expected


def test_geometry_independent_of_elapsed_time():
    notes = make_notes([
        (0, 0, 480),
        (0, 480, 960),
    ])

    first = build_note_indexes(notes)[0]

    notes["start_sec"] = [0, 20]
    notes["duration_sec"] = [20, 40]

    second = build_note_indexes(notes)[0]

    np.testing.assert_array_equal(
        first.starts, second.starts
    )

    np.testing.assert_array_equal(
        first.ends, second.ends
    )


def test_negative_duration_rejected():
    with pytest.raises(ValueError):
        build_note_indexes(
            make_notes([(0, 100, -1)])
        )
