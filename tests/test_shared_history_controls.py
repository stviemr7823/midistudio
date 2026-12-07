"""Shared graphical history qualification."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import mido
import pytest

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication

from midi_studio.engine.midi_reader import analyze_midi
from midi_studio.midi.working_copy import WorkingMidi

from midi_studio.ui import main_window as main

from midi_studio.ui.performance_window import (
    PerformanceWindow,
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def owner(tmp_path):
    path = tmp_path / "history-controls.mid"

    midi = mido.MidiFile(
        type=1,
        ticks_per_beat=480,
    )

    conductor = midi.add_track("Suite")

    conductor.append(
        mido.MetaMessage(
            "set_tempo",
            tempo=500000,
        )
    )

    track = midi.add_track("Instrument")

    track.append(mido.Message(
        "program_change",
        channel=2,
        program=60,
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
        time=1920,
    ))

    midi.save(path)

    with WorkingMidi(path) as document:
        yield document


@pytest.fixture
def editor(app):
    widget = PerformanceWindow()

    yield widget

    widget.close()


@pytest.fixture
def window(owner, editor):
    fake = SimpleNamespace(
        _working_midi=owner,
        active_doc=analyze_midi(
            owner.working_path
        ),
        _pending_working_midi=None,
        _load_thread=None,
        live_player=Mock(),
        sf_stack=None,
        batch_runner=Mock(),
        setWindowTitle=Mock(),
        _prepare_live_playback=Mock(
            return_value=True
        ),
        viewport_tabs=Mock(),
        channel_panel=Mock(),
        analysis_panel=Mock(),
        tabs=Mock(),
        log=Mock(),
        _refresh_diagnostics=Mock(),
        _seek_playback=Mock(),
        _metadata_allowed=lambda: True,
        edit_metadata_act=Mock(),
        save_act=Mock(),
        save_as_act=Mock(),
        revert_act=Mock(),
        undo_act=QAction("Undo", editor),
        redo_act=QAction("Redo", editor),
    )

    fake.live_player.current_tick.return_value = 960

    fake.live_player.is_playing = False
    fake.live_player.is_paused = False

    fake.batch_runner.is_running = False

    fake.viewport_tabs.performance_window = editor

    fake._patch_allowed = (
        lambda: main.MainWindow._patch_allowed(fake)
    )

    fake._update_patch_controls = (
        lambda: main.MainWindow._update_patch_controls(
            fake
        )
    )

    for action in (
        fake.undo_act,
        editor.undo_act,
    ):
        action.triggered.connect(
            lambda: main.MainWindow._undo_transaction(
                fake
            )
        )

    for action in (
        fake.redo_act,
        editor.redo_act,
    ):
        action.triggered.connect(
            lambda: main.MainWindow._redo_transaction(
                fake
            )
        )

    fake._update_patch_controls()

    return fake


def content(owner):
    return owner.working_path.read_bytes()


def state(owner):
    return (
        content(owner),
        owner.revision,
        owner.undo_depth,
        owner.redo_depth,
        owner.dirty,
        owner.fingerprint,
    )


def change_instrument(window):
    main.MainWindow._apply_patch(
        window, 2, 71
    )


def undo(window):
    return main.MainWindow._undo_transaction(
        window
    )


def redo(window):
    return main.MainWindow._redo_transaction(
        window
    )


def test_empty_history_disables_both_windows(
    window, editor
):
    assert not window.undo_act.isEnabled()
    assert not window.redo_act.isEnabled()

    assert not editor.undo_act.isEnabled()
    assert not editor.redo_act.isEnabled()

    assert not editor.undo_button.isEnabled()
    assert not editor.redo_button.isEnabled()


def test_instrument_edit_enables_shared_undo(
    window, owner, editor
):
    change_instrument(window)

    assert owner.undo_depth == 1

    assert window.undo_act.isEnabled()
    assert editor.undo_act.isEnabled()

    assert window.undo_act.text() == (
        "Undo Change Instrument"
    )

    assert editor.undo_act.text() == "Undo"

    assert editor.undo_act.toolTip() == (
        window.undo_act.text()
    )


def test_shared_undo_redo(window, owner, editor):
    original = content(owner)

    change_instrument(window)

    modified = content(owner)

    # Undo from the Performance Editor.
    editor.undo_button.click()

    assert content(owner) == original
    assert not owner.dirty

    assert not window.undo_act.isEnabled()
    assert not editor.undo_act.isEnabled()

    assert window.redo_act.isEnabled()
    assert editor.redo_act.isEnabled()

    assert editor.redo_act.text() == "Redo"

    assert editor.redo_act.toolTip() == (
        "Redo Change Instrument"
    )

    assert window.redo_act.text() == (
        editor.redo_act.toolTip()
    )

    # Redo from the main application.
    window.redo_act.trigger()

    assert content(owner) == modified

    assert owner.dirty
    assert owner.revision == 3

    assert editor.undo_act.isEnabled()
    assert not editor.redo_act.isEnabled()


def test_reverse_window_direction(
    window, owner, editor
):
    original = content(owner)

    change_instrument(window)

    modified = content(owner)

    window.undo_act.trigger()

    assert content(owner) == original

    editor.redo_button.click()

    assert content(owner) == modified


def test_undo_refreshes_active_document(
    window, owner
):
    change_instrument(window)

    assert (
        window.active_doc.channels[2].program
        == 71
    )

    window.active_doc.prepared_analysis = object()

    assert undo(window)

    assert (
        window.active_doc.channels[2].program
        == 60
    )

    assert window.active_doc.prepared_analysis is None

    assert window.active_doc.filepath == (
        owner.working_path
    )

    assert not owner.dirty


def test_redo_refreshes_active_document(
    window, owner
):
    change_instrument(window)

    assert undo(window)
    assert redo(window)

    assert (
        window.active_doc.channels[2].program
        == 71
    )

    assert owner.dirty


def test_undo_preserves_musical_position(window):
    change_instrument(window)

    window._seek_playback.reset_mock()

    assert undo(window)

    window._seek_playback.assert_called_once_with(
        pytest.approx(1.0)
    )


def test_redo_preserves_musical_position(window):
    change_instrument(window)
    undo(window)

    window._seek_playback.reset_mock()

    assert redo(window)

    window._seek_playback.assert_called_once_with(
        pytest.approx(1.0)
    )


@pytest.mark.parametrize(
    "restriction",
    [
        "playing",
        "batch",
        "loading",
        "pending",
    ],
)
def test_history_respects_edit_restrictions(
    window, owner, editor, restriction
):
    change_instrument(window)

    before = state(owner)

    if restriction == "playing":
        window.live_player.is_playing = True

    elif restriction == "batch":
        window.batch_runner.is_running = True

    elif restriction == "loading":
        window._load_thread = object()

    elif restriction == "pending":
        window._pending_working_midi = object()

    window._update_patch_controls()

    assert not window.undo_act.isEnabled()
    assert not editor.undo_act.isEnabled()

    assert not undo(window)
    assert not redo(window)

    assert state(owner) == before


def test_empty_history_does_not_refresh(window):
    assert not undo(window)
    assert not redo(window)

    window.viewport_tabs.set_document.assert_not_called()


def test_failed_validation_preserves_history(
    window, owner, editor
):
    change_instrument(window)

    before = state(owner)
    active = window.active_doc

    with patch.object(
        main,
        "analyze_midi",
        side_effect=ValueError(
            "Rejected history candidate"
        ),
    ):
        with patch.object(
            main.QMessageBox,
            "warning",
        ) as warning:
            assert not undo(window)

            warning.assert_called_once()

    assert state(owner) == before

    assert window.active_doc is active
    assert editor.undo_act.isEnabled()


def test_new_edit_discards_redo(
    window, owner, editor
):
    change_instrument(window)

    undo(window)

    assert editor.redo_act.isEnabled()

    main.MainWindow._apply_patch(
        window, 2, 72
    )

    assert not owner.can_redo

    assert not window.redo_act.isEnabled()
    assert not editor.redo_act.isEnabled()


def test_saved_checkpoint_title(window, owner):
    change_instrument(window)

    owner.save(
        owner.plan_save(),
        overwrite=True,
    )

    assert not owner.dirty

    assert undo(window)

    assert owner.dirty

    assert (
        window.setWindowTitle.call_args.args[0]
        .endswith(" *")
    )

    assert redo(window)

    assert not owner.dirty

    assert not (
        window.setWindowTitle.call_args.args[0]
        .endswith(" *")
    )


def test_clean_revert_clears_history(
    window, owner, editor
):
    change_instrument(window)

    owner.save(
        owner.plan_save(),
        overwrite=True,
    )

    assert not owner.dirty
    assert owner.can_undo

    before = content(owner)
    revision = owner.revision

    with patch.object(
        main.QMessageBox,
        "question",
        return_value=(
            main.QMessageBox.StandardButton.Yes
        ),
    ):
        assert main.MainWindow._revert_midi(
            window
        )

    assert content(owner) == before
    assert owner.revision == revision

    assert not owner.can_undo
    assert not owner.can_redo

    assert not editor.undo_act.isEnabled()
    assert not window.undo_act.isEnabled()


def test_cancel_clean_revert_preserves_history(
    window, owner
):
    change_instrument(window)

    owner.save(
        owner.plan_save(),
        overwrite=True,
    )

    before = state(owner)

    with patch.object(
        main.QMessageBox,
        "question",
        return_value=(
            main.QMessageBox.StandardButton.Cancel
        ),
    ):
        assert not main.MainWindow._revert_midi(
            window
        )

    assert state(owner) == before


def test_no_document_disables_history(
    window, editor
):
    window._working_midi = None
    window.active_doc = None

    window._update_patch_controls()

    assert not window.undo_act.isEnabled()
    assert not window.redo_act.isEnabled()

    assert not editor.undo_act.isEnabled()
    assert not editor.redo_act.isEnabled()


def test_editor_shortcuts(editor):
    assert editor.undo_act.shortcut().toString() == (
        "Ctrl+Z"
    )

    assert {
        shortcut.toString()
        for shortcut in editor.redo_act.shortcuts()
    } == {
        "Ctrl+Shift+Z",
        "Ctrl+Y",
    }


def test_editor_reopening_preserves_action_state(
    window, editor
):
    change_instrument(window)

    editor.close()
    editor.open_editor()

    assert editor.undo_act.isEnabled()

    assert editor.undo_act.text() == "Undo"

    assert editor.undo_act.toolTip() == (
        "Undo Change Instrument"
    )


def test_paused_history_available(
    window, owner, editor
):
    change_instrument(window)

    window.live_player.is_paused = True

    window._update_patch_controls()

    assert window.undo_act.isEnabled()
    assert editor.undo_act.isEnabled()

    assert undo(window)

    window.live_player.restore_paused_position.assert_called_once()

    assert not owner.dirty

    assert editor.redo_act.isEnabled()


def test_paused_history_does_not_start_playback(
    window, owner
):
    change_instrument(window)

    window.live_player.is_paused = True

    assert undo(window)

    window.live_player.play.assert_not_called()
    window.live_player.pause.assert_not_called()
