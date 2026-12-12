"""Shared post-transaction document refresh qualification."""

import ast

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import mido
import pytest

from PySide6.QtWidgets import QApplication

from midi_studio.engine.midi_reader import analyze_midi

from midi_studio.midi.working_copy import WorkingMidi

from midi_studio.ui import main_window as main


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def owner(tmp_path):
    path = tmp_path / "refresh-specimen.mid"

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

    conductor.append(
        mido.MetaMessage(
            "time_signature",
            numerator=4,
            denominator=4,
        )
    )

    track = midi.add_track("Instrument")

    track.append(
        mido.Message(
            "program_change",
            channel=2,
            program=60,
        )
    )

    track.append(
        mido.Message(
            "note_on",
            channel=2,
            note=60,
            velocity=80,
        )
    )

    track.append(
        mido.Message(
            "note_off",
            channel=2,
            note=60,
            time=1920,
        )
    )

    midi.save(path)

    with WorkingMidi(path) as document:
        yield document


@pytest.fixture
def doc(owner):
    return analyze_midi(
        owner.working_path
    )


@pytest.fixture
def window(owner, doc, app):
    fake = SimpleNamespace(
        _working_midi=owner,
        active_doc=doc,
        _metadata_allowed=lambda: True,
        _patch_allowed=lambda: True,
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
        _update_patch_controls=Mock(),
        _acoustic_diagnostics=[
            "Stale acoustic evidence"
        ],
    )

    fake.live_player.current_tick.return_value = 480

    return fake


def refresh(window, owner, doc, tick=480, **kwargs):
    main.MainWindow._refresh_after_transaction(
        window,
        owner,
        doc,
        tick,
        **kwargs,
    )


def test_publish_active_document(
    window, owner, doc
):
    window.active_doc = object()

    refresh(window, owner, doc)

    assert window.active_doc is doc

    assert doc.filepath == owner.working_path

    assert doc.display_path == owner.source_path


def test_invalidate_stale_analysis(
    window, owner, doc
):
    doc.prepared_analysis = object()

    refresh(window, owner, doc)

    assert doc.prepared_analysis is None

    assert window._acoustic_diagnostics == []


def test_refresh_all_consumers_once(
    window, owner, doc
):
    refresh(window, owner, doc)

    window.batch_runner.set_active_document.assert_called_once_with(
        doc
    )

    window.viewport_tabs.set_document.assert_called_once_with(
        doc
    )

    window.channel_panel.set_document.assert_called_once_with(
        doc
    )

    window.analysis_panel.set_document.assert_called_once_with(
        doc
    )

    window._prepare_live_playback.assert_called_once_with(
        doc
    )

    window._refresh_diagnostics.assert_called_once()

    window._update_patch_controls.assert_called_once()


def test_preserve_musical_tick(
    window, owner, doc
):
    refresh(
        window, owner, doc,
        tick=960,
    )

    window._seek_playback.assert_called_once_with(
        pytest.approx(1.0)
    )


def test_position_uses_new_tempo_map(
    window, owner
):
    def slower(midi):
        for track in midi.tracks:
            for message in track:
                if message.type == "set_tempo":
                    message.tempo = 1000000

    owner.edit(
        slower,
        label="Adjust Tempo",
    )

    candidate = analyze_midi(
        owner.working_path
    )

    refresh(
        window, owner, candidate,
        tick=960,
    )

    # Two quarter notes at 60 BPM.

    window._seek_playback.assert_called_once_with(
        pytest.approx(2.0)
    )


def test_position_clamped_to_duration(
    window, owner, doc
):
    refresh(
        window, owner, doc,
        tick=100000,
    )

    window._seek_playback.assert_called_once_with(
        doc.duration_seconds
    )


def test_negative_position_clamped(
    window, owner, doc
):
    refresh(
        window, owner, doc,
        tick=-480,
    )

    window._seek_playback.assert_called_once_with(
        0.0
    )


def test_clean_title(
    window, owner, doc
):
    refresh(window, owner, doc)

    window.setWindowTitle.assert_called_once_with(
        f"MIDI Studio — {owner.source_path.name}"
    )


def test_modified_title(
    window, owner
):
    owner.edit(
        lambda midi: midi.tracks[0].insert(
            0,
            mido.MetaMessage(
                "text",
                text="Modified",
            ),
        )
    )

    candidate = analyze_midi(
        owner.working_path
    )

    refresh(window, owner, candidate)

    window.setWindowTitle.assert_called_once_with(
        f"MIDI Studio — {owner.source_path.name} *"
    )


def test_refresh_does_not_change_tabs_by_default(
    window, owner, doc
):
    refresh(window, owner, doc)

    window.tabs.setCurrentWidget.assert_not_called()


def test_metadata_requests_analysis_tab(
    window, owner, doc
):
    refresh(
        window, owner, doc,
        show_analysis=True,
    )

    window.tabs.setCurrentWidget.assert_called_once_with(
        window.analysis_panel
    )


def test_optional_transaction_log(
    window, owner, doc
):
    refresh(
        window, owner, doc,
        message="Transaction completed",
    )

    window.log.appendPlainText.assert_called_once_with(
        "Transaction completed"
    )


def test_playback_unavailable_fallback(
    window, owner, doc
):
    window._prepare_live_playback.return_value = False

    with patch.object(
        main,
        "apply_soundfont_stack",
    ) as fallback:
        refresh(
            window, owner, doc
        )

        fallback.assert_called_once()

        assert fallback.call_args.args[0] is doc

    window.viewport_tabs.set_document.assert_called_once_with(
        doc
    )

    window.analysis_panel.set_document.assert_called_once_with(
        doc
    )

    window._update_patch_controls.assert_called_once()


def test_refresh_does_not_mutate_history(
    window, owner, doc
):
    before = (
        owner.working_path.read_bytes(),
        owner.revision,
        owner.undo_depth,
        owner.redo_depth,
        owner.fingerprint,
        owner.dirty,
    )

    refresh(window, owner, doc)

    after = (
        owner.working_path.read_bytes(),
        owner.revision,
        owner.undo_depth,
        owner.redo_depth,
        owner.fingerprint,
        owner.dirty,
    )

    assert before == after


def test_patch_uses_shared_refresh(
    window, owner
):
    actual = (
        main.MainWindow._refresh_after_transaction
    )

    with patch.object(
        main.MainWindow,
        "_refresh_after_transaction",
        wraps=actual,
    ) as shared:
        main.MainWindow._apply_patch(
            window, 2, 71
        )

        shared.assert_called_once()

    assert owner.undo_depth == 1

    assert window.active_doc.channels[2].program == 71

    window.analysis_panel.set_document.assert_called_once()


def test_metadata_uses_shared_refresh(
    window, owner
):
    actual = (
        main.MainWindow._refresh_after_transaction
    )

    with patch.object(
        main.MainWindow,
        "_refresh_after_transaction",
        wraps=actual,
    ) as shared:
        main.MainWindow._apply_metadata(
            window,
            {"title": "New title"},
        )

        shared.assert_called_once()

    assert owner.undo_depth == 1

    window.analysis_panel.set_document.assert_called_once()

    window.tabs.setCurrentWidget.assert_called_once_with(
        window.analysis_panel
    )


def test_revert_uses_shared_refresh(
    window, owner
):
    main.MainWindow._apply_patch(
        window, 2, 71
    )

    assert owner.dirty

    actual = (
        main.MainWindow._refresh_after_transaction
    )

    with patch.object(
        main.QMessageBox,
        "question",
        return_value=(
            main.QMessageBox.StandardButton.Yes
        ),
    ):
        with patch.object(
            main.MainWindow,
            "_refresh_after_transaction",
            wraps=actual,
        ) as shared:
            assert main.MainWindow._revert_midi(
                window
            )

            shared.assert_called_once()

    assert not owner.dirty

    assert not owner.can_undo
    assert not owner.can_redo

    assert window.active_doc.channels[2].program == 60


def test_failed_edit_does_not_refresh(
    window, owner
):
    with patch.object(
        main.QMessageBox,
        "warning",
    ):
        with patch.object(
            main.MainWindow,
            "_refresh_after_transaction",
        ) as shared:
            main.MainWindow._apply_patch(
                window, 2, 128
            )

            shared.assert_not_called()

    assert owner.revision == 0

    window.viewport_tabs.set_document.assert_not_called()


def test_noop_metadata_does_not_refresh(
    window, owner
):
    with patch.object(
        main.MainWindow,
        "_refresh_after_transaction",
    ) as shared:
        main.MainWindow._apply_metadata(
            window,
            {},
        )

        shared.assert_not_called()

    assert owner.revision == 0


def test_refresh_has_nine_production_callers():
    path = (
        Path(__file__).resolve().parents[1]
        / "midi_studio/ui/main_window.py"
    )

    tree = ast.parse(
        path.read_text(encoding="utf-8")
    )

    callers = []

    for node in ast.walk(tree):
        if not isinstance(
            node, ast.FunctionDef
        ):
            continue

        for expression in ast.walk(node):
            if not isinstance(
                expression, ast.Call
            ):
                continue

            func = expression.func

            if (
                isinstance(func, ast.Attribute)
                and func.attr
                == "_refresh_after_transaction"
            ):
                callers.append(node.name)

    assert sorted(callers) == [
        "_apply_dynamics_transaction",
        "_apply_history_transaction",
        "_apply_metadata",
        "_apply_patch",
        "_apply_tempo_transaction",
        "_change_event_map_controller",
        "_edit_event_map_value",
        "_edit_initial_effects",
        "_revert_midi",
    ]
