"""Graphical tempo contour qualification."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import mido
import pytest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from midi_studio.engine.midi_reader import analyze_midi

from midi_studio.midi.working_copy import WorkingMidi

from midi_studio.midi.tempo_edit import (
    MAX_RAMP_POINTS,
    tempo_events,
    prevailing_tempo,
    plan_tempo_contour,
    apply_tempo_plan,
)

from midi_studio.ui.performance_selection import (
    select_passage,
)

from midi_studio.ui.viewport_performance import (
    PerformanceViewport,
)

from midi_studio.ui import main_window as main


def specimen():
    midi = mido.MidiFile(
        type=1,
        ticks_per_beat=480,
    )

    track = midi.add_track("Conductor")

    track.append(mido.MetaMessage(
        "set_tempo",
        tempo=500000,
    ))

    track.append(mido.MetaMessage(
        "end_of_track",
        time=7680,
    ))

    notes = midi.add_track("Violin")

    for index in range(16):
        pitch = 60 + index % 7

        notes.append(mido.Message(
            "note_on",
            channel=2,
            note=pitch,
            velocity=80,
        ))

        notes.append(mido.Message(
            "note_off",
            channel=2,
            note=pitch,
            time=480,
        ))

    return midi


def bpm_at(events, tick):
    return 60000000 / prevailing_tempo(
        events, tick
    )


def test_contour_restores_outside_tempo():
    midi = specimen()

    plan = plan_tempo_contour(
        midi,
        1920,
        3840,
        [
            (1920, 120),
            (2880, 80),
            (3839, 100),
        ],
    )

    assert plan.changed

    events = plan.proposed_events

    assert bpm_at(events, 1919) == 120
    assert bpm_at(events, 1920) == 120
    assert bpm_at(events, 2880) == 80
    assert bpm_at(events, 3839) == 100
    assert bpm_at(events, 3840) == 120


def test_single_point_sets_passage():
    plan = plan_tempo_contour(
        specimen(),
        1920,
        3840,
        [(2880, 80)],
    )

    assert bpm_at(
        plan.proposed_events, 1920
    ) == 80

    assert bpm_at(
        plan.proposed_events, 3839
    ) == 80

    assert bpm_at(
        plan.proposed_events, 3840
    ) == 120


def test_reverse_contour():
    points = [
        (1920, 120),
        (2880, 80),
        (3839, 100),
    ]

    assert plan_tempo_contour(
        specimen(), 1920, 3840, points
    ) == plan_tempo_contour(
        specimen(),
        1920,
        3840,
        reversed(points),
    )


def test_repeated_position_last_value():
    plan = plan_tempo_contour(
        specimen(),
        1920,
        3840,
        [
            (2880, 100),
            (2880, 80),
        ],
    )

    assert bpm_at(
        plan.proposed_events, 2880
    ) == 80


def test_contour_bounded():
    plan = plan_tempo_contour(
        specimen(),
        0,
        7680,
        [
            (
                tick,
                80 + tick % 40,
            )
            for tick in range(7680)
        ],
    )

    assert len(
        plan.proposed_events
    ) <= MAX_RAMP_POINTS


def test_contour_preserves_notes():
    midi = specimen()

    before = [
        message.dict()
        for message in midi.tracks[1]
    ]

    plan = plan_tempo_contour(
        midi,
        1920,
        3840,
        [
            (1920, 120),
            (3839, 80),
        ],
    )

    assert apply_tempo_plan(
        midi, plan
    )

    assert [
        message.dict()
        for message in midi.tracks[1]
    ] == before


@pytest.mark.parametrize(
    "points",
    [
        [],
        [(1920, -1)],
        [(1920, 401)],
        [(float("nan"), 80)],
    ],
)
def test_invalid_contour(points):
    with pytest.raises(ValueError):
        plan_tempo_contour(
            specimen(),
            1920,
            3840,
            points,
        )


def test_noop_contour():
    plan = plan_tempo_contour(
        specimen(),
        1920,
        3840,
        [(2880, 120)],
    )

    assert not plan.changed


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def owner(tmp_path):
    path = tmp_path / "contour.mid"

    specimen().save(path)

    with WorkingMidi(path) as document:
        yield document


@pytest.fixture
def workspace(owner, app):
    widget = PerformanceViewport()

    widget.resize(1200, 800)

    widget.set_document(
        analyze_midi(owner.working_path)
    )

    widget.set_tempo_edit_allowed(True)

    widget.show()

    app.processEvents()

    widget.canvas._set_selection(
        select_passage(
            widget.canvas._doc.measure_map,
            2000,
            3000,
        )
    )

    yield widget

    widget.close()


@pytest.fixture
def window(owner, workspace):
    fake = SimpleNamespace(
        _working_midi=owner,
        _tempo_pending=None,
        _contour_source=None,
        active_doc=workspace.canvas._doc,
        _patch_allowed=lambda: True,
        sf_stack=None,
        live_player=Mock(),
        viewport_tabs=SimpleNamespace(
            performance_window=SimpleNamespace(
                workspace=workspace
            )
        ),
    )

    fake.live_player.current_tick.return_value = 2400

    workspace.contour_begin_requested.connect(
        lambda:
            main.MainWindow._begin_contour_transaction(
                fake
            )
    )

    workspace.tempo_preview_requested.connect(
        lambda request:
            main.MainWindow._preview_tempo_transaction(
                fake, request
            )
    )

    workspace.tempo_apply_requested.connect(
        lambda:
            main.MainWindow._apply_tempo_transaction(
                fake
            )
    )

    workspace.tempo_cancel_requested.connect(
        lambda:
            main.MainWindow._cancel_tempo_transaction(
                fake
            )
    )

    return fake


def point(workspace, tick, bpm):
    canvas = workspace.canvas

    rect = canvas.tempo_rect()

    x = rect.left() + (
        canvas.viewport.tick_to_x(
            tick, rect.width()
        )
    )

    y = canvas._tempo_curve.bpm_to_y(
        bpm,
        rect.top(),
        rect.height(),
    )

    return QPoint(
        round(x), round(y)
    )


def arm(workspace):
    workspace.draw_contour_button.setChecked(
        True
    )


def test_draw_mode_not_armed_by_default(
    workspace,
):
    assert not (
        workspace.draw_contour_button.isChecked()
    )

    assert not workspace.canvas.contour_active


def test_draw_mode_requires_selection(
    workspace,
):
    workspace.canvas.clear_selection()

    assert not (
        workspace.draw_contour_button.isEnabled()
    )


def test_draw_mode_disables_numeric_preview(
    workspace,
):
    arm(workspace)

    assert not (
        workspace.tempo_preview_button.isEnabled()
    )


def test_unarmed_click_is_read_only(
    workspace, window, owner
):
    QTest.mouseClick(
        workspace.canvas,
        Qt.MouseButton.LeftButton,
        pos=point(
            workspace, 2400, 80
        ),
    )

    assert owner.revision == 0
    assert owner.undo_depth == 0


def test_preview_during_gesture(
    workspace, window, owner
):
    arm(workspace)

    before = owner.working_path.read_bytes()

    QTest.mousePress(
        workspace.canvas,
        Qt.MouseButton.LeftButton,
        pos=point(
            workspace, 2400, 80
        ),
    )

    assert workspace.canvas.contour_active

    assert workspace.canvas._tempo_preview is not None

    assert owner.working_path.read_bytes() == before

    assert owner.undo_depth == 0

    QTest.keyClick(
        workspace.canvas,
        Qt.Key.Key_Escape,
    )

    assert not workspace.canvas.contour_active

    assert workspace.canvas._tempo_preview is None


def test_release_commits_one_transaction(
    workspace, window, owner
):
    arm(workspace)

    original = owner.working_path.read_bytes()

    canvas = workspace.canvas

    with patch.object(
        main.MainWindow,
        "_refresh_after_transaction",
    ) as refresh:
        QTest.mousePress(
            canvas,
            Qt.MouseButton.LeftButton,
            pos=point(
                workspace, 2200, 100
            ),
        )

        destination = point(
            workspace, 3600, 60
        )

        QTest.mouseMove(
            canvas, destination
        )

        assert owner.revision == 0

        QTest.mouseRelease(
            canvas,
            Qt.MouseButton.LeftButton,
            pos=destination,
        )

        refresh.assert_called_once()

    assert owner.revision == 1
    assert owner.undo_depth == 1

    assert owner.undo_label == (
        "Draw Tempo Contour"
    )

    assert not canvas.contour_active

    assert owner.undo()

    assert owner.working_path.read_bytes() == original


def test_escape_cancels_without_commit(
    workspace, window, owner
):
    arm(workspace)

    canvas = workspace.canvas

    position = point(
        workspace, 2400, 80
    )

    QTest.mousePress(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=position,
    )

    QTest.keyClick(
        canvas,
        Qt.Key.Key_Escape,
    )

    QTest.mouseRelease(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=position,
    )

    assert owner.revision == 0
    assert owner.undo_depth == 0

    assert window._tempo_pending is None
    assert window._contour_source is None

    assert canvas.selection is not None


def test_outside_passage_does_not_draw(
    workspace, window, owner
):
    arm(workspace)

    QTest.mouseClick(
        workspace.canvas,
        Qt.MouseButton.LeftButton,
        pos=point(
            workspace, 960, 80
        ),
    )

    assert owner.revision == 0


def test_editing_restriction_cancels_gesture(
    workspace, window, owner
):
    arm(workspace)

    position = point(
        workspace, 2400, 80
    )

    QTest.mousePress(
        workspace.canvas,
        Qt.MouseButton.LeftButton,
        pos=position,
    )

    workspace.set_tempo_edit_allowed(
        False
    )

    assert not workspace.canvas.contour_active

    assert not (
        workspace.draw_contour_button.isChecked()
    )

    QTest.mouseRelease(
        workspace.canvas,
        Qt.MouseButton.LeftButton,
        pos=position,
    )

    assert owner.revision == 0
    assert owner.undo_depth == 0


def test_stale_drawing_is_rejected(
    workspace, window, owner
):
    arm(workspace)

    canvas = workspace.canvas

    position = point(
        workspace, 2400, 80
    )

    QTest.mousePress(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=position,
    )

    owner.edit(
        lambda midi: midi.tracks[0].insert(
            0,
            mido.MetaMessage(
                "text",
                text="Changed during drawing",
            ),
        )
    )

    before = owner.working_path.read_bytes()

    QTest.mouseRelease(
        canvas,
        Qt.MouseButton.LeftButton,
        pos=position,
    )

    assert owner.revision == 1
    assert owner.undo_depth == 1

    assert owner.working_path.read_bytes() == before
