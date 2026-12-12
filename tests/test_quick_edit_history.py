"""Production quick edits sharing WorkingMidi history."""

import ast

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import mido
import pytest

from PySide6.QtWidgets import QApplication

from midi_studio.midi.working_copy import WorkingMidi

from midi_studio.midi.metadata import (
    edit_metadata,
    read_metadata,
)

from midi_studio.midi.patch_edit import (
    set_channel_patch,
)

from midi_studio.engine.midi_reader import analyze_midi

from midi_studio.ui import main_window as main


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "quick-edit-specimen.mid"

    midi = mido.MidiFile(
        type=1,
        ticks_per_beat=480,
    )

    conductor = midi.add_track("Suite")

    conductor.append(mido.MetaMessage(
        "text",
        text="Composer: Example",
    ))

    conductor.append(mido.MetaMessage(
        "set_tempo",
        tempo=500000,
    ))

    conductor.append(mido.MetaMessage(
        "time_signature",
        numerator=4,
        denominator=4,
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
            "note_on",
            channel=channel,
            note=60 + channel,
            velocity=80,
        ))

        track.append(mido.Message(
            "note_off",
            channel=channel,
            note=60 + channel,
            time=480,
        ))

    midi.save(str(path))

    return path


@pytest.fixture
def doc(source):
    with WorkingMidi(source) as document:
        yield document


def content(doc):
    return doc.working_path.read_bytes()


def metadata(doc):
    return read_metadata(
        mido.MidiFile(str(doc.working_path))
    )


def program(doc, channel):
    midi = mido.MidiFile(str(doc.working_path))

    programs = [
        message.program
        for track in midi.tracks
        for message in track
        if message.type == "program_change"
        and message.channel == channel
    ]

    return programs[-1]


def test_instrument_transaction_label(doc):
    assert set_channel_patch(doc, 2, 71)

    assert doc.undo_label == (
        "Change Instrument"
    )

    assert program(doc, 2) == 71


def test_metadata_transaction_label(doc):
    assert edit_metadata(
        doc, {"composer": "New author"}
    )

    assert doc.undo_label == (
        "Edit Composition Metadata"
    )

    assert metadata(doc).composer == "New author"


def test_mixed_production_history(doc):
    snapshots = [content(doc)]

    assert set_channel_patch(doc, 2, 71)
    snapshots.append(content(doc))

    assert edit_metadata(
        doc,
        {"title": "Sonata", "composer": "New author"},
    )

    snapshots.append(content(doc))

    assert set_channel_patch(doc, 4, 49)
    snapshots.append(content(doc))

    assert doc.undo_depth == 3

    for expected, label in zip(
        reversed(snapshots[:-1]),
        (
            "Change Instrument",
            "Edit Composition Metadata",
            "Change Instrument",
        ),
    ):
        assert doc.undo_label == label
        assert doc.undo()
        assert content(doc) == expected
        assert doc.redo_label == label

    assert not doc.dirty

    for expected in snapshots[1:]:
        assert doc.redo()
        assert content(doc) == expected

    assert program(doc, 2) == 71
    assert program(doc, 4) == 49
    assert metadata(doc).title == "Sonata"


def test_metadata_noop_preserves_redo(doc):
    set_channel_patch(doc, 2, 71)

    edit_metadata(
        doc, {"composer": "New author"}
    )

    doc.undo()

    before = (
        content(doc),
        doc.revision,
        doc.undo_depth,
        doc.redo_depth,
        doc.redo_label,
    )

    assert not edit_metadata(
        doc, {"composer": "Example"}
    )

    assert (
        content(doc),
        doc.revision,
        doc.undo_depth,
        doc.redo_depth,
        doc.redo_label,
    ) == before


def test_patch_noop_preserves_history(doc):
    set_channel_patch(doc, 2, 71)

    revision = doc.revision

    assert not set_channel_patch(
        doc, 2, 71
    )

    assert doc.revision == revision
    assert doc.undo_depth == 1


def test_invalid_production_edits(doc):
    set_channel_patch(doc, 2, 71)

    before = content(doc)

    with pytest.raises(ValueError):
        edit_metadata(
            doc, {"unknown_field": "invalid"}
        )

    with pytest.raises(ValueError):
        set_channel_patch(doc, 2, 128)

    assert content(doc) == before
    assert doc.undo_depth == 1
    assert doc.revision == 1


def test_saved_checkpoint_mixed_edits(doc):
    set_channel_patch(doc, 2, 71)

    saved = content(doc)

    doc.save(
        doc.plan_save(),
        overwrite=True,
    )

    edit_metadata(
        doc, {"title": "Sonata"}
    )

    assert doc.dirty

    assert doc.undo()

    assert content(doc) == saved
    assert not doc.dirty

    assert doc.redo()
    assert doc.dirty


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(doc, app):
    parsed = analyze_midi(doc.working_path)

    fake = SimpleNamespace(
        _metadata_allowed=lambda: True,
        _patch_allowed=lambda: True,
        _working_midi=doc,
        active_doc=parsed,
        live_player=Mock(),
        sf_stack=None,
        batch_runner=Mock(),
        setWindowTitle=Mock(),
        _prepare_live_playback=lambda document: True,
        viewport_tabs=Mock(),
        channel_panel=Mock(),
        analysis_panel=Mock(),
        tabs=Mock(),
        log=Mock(),
        _refresh_diagnostics=Mock(),
        _seek_playback=Mock(),
        _update_patch_controls=Mock(),
    )

    fake.live_player.current_tick.return_value = 240

    return fake


def test_main_window_metadata_label(
    doc, window
):
    with patch.object(
        main.QMessageBox, "warning"
    ) as warning:
        main.MainWindow._apply_metadata(
            window,
            {"title": "New title"},
        )

        warning.assert_not_called()

    assert doc.undo_depth == 1

    assert doc.undo_label == (
        "Edit Composition Metadata"
    )

    assert metadata(doc).title == "New title"

    assert (
        window.active_doc.prepared_analysis
        is None
    )

    window._seek_playback.assert_called_once()


def test_main_window_instrument_label(
    doc, window
):
    with patch.object(
        main.QMessageBox, "warning"
    ) as warning:
        main.MainWindow._apply_patch(
            window, 2, 71
        )

        warning.assert_not_called()

    assert doc.undo_depth == 1

    assert doc.undo_label == (
        "Change Instrument"
    )

    assert program(doc, 2) == 71

    window._seek_playback.assert_called_once()

    assert window._acoustic_diagnostics == []


def test_main_window_shared_history(
    doc, window
):
    original = content(doc)

    with patch.object(
        main.QMessageBox, "warning"
    ) as warning:
        main.MainWindow._apply_patch(
            window, 2, 71
        )

        intermediate = content(doc)

        main.MainWindow._apply_metadata(
            window,
            {"composer": "New author"},
        )

        warning.assert_not_called()

    assert doc.undo_depth == 2

    assert doc.undo_label == (
        "Edit Composition Metadata"
    )

    assert doc.undo()
    assert content(doc) == intermediate

    assert doc.undo_label == (
        "Change Instrument"
    )

    assert doc.undo()
    assert content(doc) == original

    assert not doc.dirty


def test_main_window_rejected_metadata(
    doc, window
):
    before = content(doc)

    with patch.object(
        main.QMessageBox, "warning"
    ) as warning:
        main.MainWindow._apply_metadata(
            window,
            {"title": "\u2603"},
        )

        warning.assert_called_once()

    assert content(doc) == before
    assert doc.undo_depth == 0
    assert doc.revision == 0

    window._seek_playback.assert_not_called()


def test_main_window_blocked_edits(
    doc, window
):
    window._patch_allowed = lambda: False
    window._metadata_allowed = lambda: False

    before = content(doc)

    main.MainWindow._apply_patch(
        window, 2, 71
    )

    main.MainWindow._apply_metadata(
        window,
        {"title": "New title"},
    )

    assert content(doc) == before
    assert doc.undo_depth == 0

    window._seek_playback.assert_not_called()


def test_all_existing_edit_calls_have_labels():
    # Inventory literal labels and explicitly approved dynamic label paths.
    root = Path(__file__).resolve().parents[1] / 'midi_studio'
    expected = {
        'midi/metadata.py': ['Edit Composition Metadata'],
        'midi/patch_edit.py': ['Change Instrument'],
        'midi/inspection/controller_configuration.py': ['Initial Reverb / Chorus'],
        'ui/main_window.py': ['Edit Composition Metadata', 'Change Instrument',
                              '@_apply_tempo_transaction', '@_apply_dynamics_transaction',
                              '@_edit_event_map_value', '@_change_event_map_controller'],
    }
    for filename, labels in expected.items():
        tree = ast.parse((root / filename).read_text())
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        found = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute) or node.func.attr != 'edit':
                continue
            label = next((kw.value for kw in node.keywords if kw.arg == 'label'), None)
            if isinstance(label, ast.Constant):
                assert isinstance(label.value, str) and label.value.strip()
                found.append(label.value)
                continue
            parent = parents[node]
            while not isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                parent = parents[parent]
            assert filename == 'ui/main_window.py'

            # The Event Map handler obtains its label from
            # the validated controller or program edit plan.
            if parent.name == '_edit_event_map_value':
                assert isinstance(label, ast.Attribute)
                assert label.attr == 'label'
                assert isinstance(label.value, ast.Name)
                assert label.value.id == 'plan'

                assert any(
                    isinstance(n, ast.Assign)
                    and isinstance(n.value, ast.Call)
                    and isinstance(n.value.func, ast.Name)
                    and n.value.func.id == 'planner'
                    and any(
                        isinstance(t, ast.Name)
                        and t.id == 'plan'
                        for t in n.targets
                    )
                    for n in ast.walk(parent)
                )

                found.append('@' + parent.name)
                continue

            if parent.name == '_change_event_map_controller':
                assert ast.unparse(label) == 'plan.label'
                # Both insertion branches select a validated destination plan;
                # deletion obtains an exact plan from the deletion planner.
                assignments = [n for n in ast.walk(parent) if isinstance(n, ast.Assign)]
                def sources(name):
                    return sorted(ast.unparse(n.value) for n in assignments
                                  if any(isinstance(t, ast.Name) and t.id == name
                                         for t in n.targets))
                assert sources('plans') == [
                    'insertion_plans(midi, channel=route.channel, midi_port=route.port, controller=cc, value=value, tick=tick)'
                ]
                assert sources('plan') == sorted([
                    'plans[tracks.index(label)]', 'plans[0]',
                    'plan_controller_delete(midi, item.event)',
                ])
                assert sources('apply') == ['apply_controller_delete', 'apply_controller_insert']
                assert ast.unparse(node.args[0]) == 'lambda candidate: apply(candidate, plan)'
                assert any(ast.unparse(n) == 'apply(midi, plan)' for n in ast.walk(parent)
                           if isinstance(n, ast.Call) and n.lineno < node.lineno)
                found.append('@' + parent.name)
                continue

            assert isinstance(label, ast.Name) and label.id == 'label'
            assert parent.name in ('_apply_tempo_transaction', '_apply_dynamics_transaction')
            # Both handlers unpack their operation label from a pending preview.
            assert any(isinstance(n, ast.Assign) and isinstance(n.value, ast.Name)
                       and n.value.id == 'pending'
                       and any(isinstance(t, ast.Tuple) and isinstance(t.elts[-1], ast.Name)
                               and t.elts[-1].id == 'label' for t in n.targets)
                       for n in ast.walk(parent))
            found.append('@' + parent.name)
        assert sorted(found) == sorted(labels)
