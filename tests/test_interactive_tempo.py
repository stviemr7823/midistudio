"""Tempo preview, publication and display qualification."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import mido
import pytest

from PySide6.QtWidgets import QApplication

from midi_studio.engine.midi_reader import analyze_midi

from midi_studio.midi.working_copy import WorkingMidi

from midi_studio.midi.tempo_edit import (
    tempo_events,
    prevailing_tempo,
    composition_extent,
    set_passage_tempo,
)

from midi_studio.ui.tempo_geometry import TempoCurve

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

    conductor = midi.add_track("Conductor")

    conductor.append(
        mido.MetaMessage(
            "set_tempo",
            tempo=500000,
        )
    )

    conductor.append(
        mido.MetaMessage(
            "end_of_track",
            time=0,
        )
    )

    track = midi.add_track("Instrument")

    for index in range(16):
        track.append(mido.Message(
            "note_on",
            channel=2,
            note=60 + index % 7,
            velocity=80,
        ))

        track.append(mido.Message(
            "note_off",
            channel=2,
            note=60 + index % 7,
            time=480,
        ))

    track.append(
        mido.MetaMessage(
            "end_of_track",
            time=0,
        )
    )

    return midi


def test_short_conductor_track():
    midi = specimen()

    extent = composition_extent(midi)

    assert set_passage_tempo(
        midi, 1920, 3840, 80
    )

    conductor = midi.tracks[0]

    assert conductor[-1].type == "end_of_track"

    assert composition_extent(midi) == extent

    assert sum(
        msg.time for msg in conductor
    ) == 3840


def test_short_conductor_serialization(tmp_path):
    midi = specimen()

    set_passage_tempo(
        midi, 1920, 3840, 80
    )

    expected = tempo_events(midi)

    path = tmp_path / "tempo.mid"

    midi.save(path)

    restored = mido.MidiFile(path)

    assert tempo_events(restored) == expected

    assert composition_extent(restored) == 7680

    assert restored.tracks[0][-1].type == (
        "end_of_track"
    )


def test_standard_scale():
    curve = TempoCurve(())

    assert curve.minimum == 20
    assert curve.maximum == 240


def test_extended_scale():
    curve = TempoCurve(
        (), "extended"
    )

    assert curve.maximum == 400


def test_fit_tempo():
    curve = TempoCurve(
        (), "fit"
    )

    assert curve.minimum < 120
    assert curve.maximum > 120

    assert (
        curve.maximum - curve.minimum
        < 100
    )


def test_preview_extends_axis():
    curve = TempoCurve(())

    curve.set_scale(
        "standard", (300,)
    )

    assert curve.maximum == 300


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def owner(tmp_path):
    path = tmp_path / "tempo-specimen.mid"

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

    selection = select_passage(
        widget.canvas._doc.measure_map,
        2000,
        3000,
    )

    widget.canvas._set_selection(
        selection
    )

    yield widget

    widget.close()


@pytest.fixture
def window(owner, workspace):
    fake = SimpleNamespace(
        _working_midi=owner,
        _tempo_pending=None,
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


def preview(workspace, bpm=80):
    workspace.tempo_value.setValue(bpm)

    workspace.tempo_preview_button.click()


def test_preview_requires_selection(workspace):
    workspace.canvas.clear_selection()

    assert not (
        workspace.tempo_preview_button.isEnabled()
    )


def test_preview_is_nonmutating(
    workspace, window, owner
):
    before = owner.working_path.read_bytes()

    preview(workspace)

    assert window._tempo_pending is not None

    assert workspace.tempo_apply_button.isEnabled()

    assert workspace.canvas._tempo_preview is not None

    assert owner.working_path.read_bytes() == before

    assert owner.revision == 0
    assert owner.undo_depth == 0

    assert not workspace.canvas.grab().isNull()


def test_cancel_preview(
    workspace, window, owner
):
    preview(workspace)

    workspace.tempo_cancel_button.click()

    assert window._tempo_pending is None

    assert workspace.canvas._tempo_preview is None

    assert not workspace.tempo_apply_button.isEnabled()

    assert owner.revision == 0


def test_value_change_invalidates_preview(
    workspace, window
):
    preview(workspace)

    workspace.tempo_value.setValue(90)

    assert window._tempo_pending is None

    assert not workspace.tempo_apply_button.isEnabled()


def test_selection_change_invalidates_preview(
    workspace, window
):
    preview(workspace)

    workspace.canvas.clear_selection()

    assert window._tempo_pending is None

    assert workspace.canvas._tempo_preview is None


def test_playback_restriction_cancels_preview(
    workspace, window
):
    preview(workspace)

    workspace.set_tempo_edit_allowed(False)

    assert window._tempo_pending is None

    assert not workspace.tempo_preview_button.isEnabled()

    assert not workspace.tempo_apply_button.isEnabled()


def test_preview_scale_choice_preserved(
    workspace, window
):
    workspace.tempo_scale_combo.setCurrentIndex(
        workspace.tempo_scale_combo.findData(
            "extended"
        )
    )

    preview(workspace)

    assert workspace.canvas._tempo_curve.maximum == 400

    workspace.tempo_cancel_button.click()

    assert workspace.canvas._tempo_curve.maximum == 400


def test_preview_noop(
    workspace, window, owner
):
    preview(workspace, 120)

    assert window._tempo_pending is None

    assert not workspace.tempo_apply_button.isEnabled()

    assert owner.undo_depth == 0


def test_apply_creates_one_transaction(
    workspace, window, owner
):
    original = owner.working_path.read_bytes()

    preview(workspace)

    with patch.object(
        main.MainWindow,
        "_refresh_after_transaction",
    ) as refresh:
        assert main.MainWindow._apply_tempo_transaction(
            window
        )

        refresh.assert_called_once()

    assert owner.undo_depth == 1

    assert owner.undo_label == "Set Tempo"

    assert owner.revision == 1

    midi = mido.MidiFile(
        owner.working_path
    )

    events = tempo_events(midi)

    assert prevailing_tempo(
        events, 1920
    ) == 750000

    assert prevailing_tempo(
        events, 3840
    ) == 500000

    assert owner.undo()

    assert (
        owner.working_path.read_bytes()
        == original
    )


def test_scale_transaction(
    workspace, window, owner
):
    workspace.tempo_operation.setCurrentIndex(
        workspace.tempo_operation.findData(
            "scale"
        )
    )

    preview(workspace, 50)

    with patch.object(
        main.MainWindow,
        "_refresh_after_transaction",
    ):
        assert main.MainWindow._apply_tempo_transaction(
            window
        )

    assert owner.undo_label == "Scale Tempo"

    events = tempo_events(
        mido.MidiFile(owner.working_path)
    )

    assert prevailing_tempo(
        events, 1920
    ) == 1000000


def test_ramp_transaction(
    workspace, window, owner
):
    workspace.tempo_operation.setCurrentIndex(
        workspace.tempo_operation.findData(
            "ramp"
        )
    )

    workspace.tempo_end_value.setValue(60)

    preview(workspace, 120)

    with patch.object(
        main.MainWindow,
        "_refresh_after_transaction",
    ):
        assert main.MainWindow._apply_tempo_transaction(
            window
        )

    assert owner.undo_label == "Tempo Ramp"

    events = tempo_events(
        mido.MidiFile(owner.working_path)
    )

    assert prevailing_tempo(
        events, 1920
    ) == 500000

    assert prevailing_tempo(
        events, 3839
    ) == 1000000

    assert prevailing_tempo(
        events, 3840
    ) == 500000


def test_stale_preview_rejected(
    workspace, window, owner
):
    preview(workspace)

    owner.edit(
        lambda midi: midi.tracks[0].insert(
            0,
            mido.MetaMessage(
                "text",
                text="Changed since preview",
            ),
        )
    )

    before = owner.working_path.read_bytes()

    assert not main.MainWindow._apply_tempo_transaction(
        window
    )

    assert owner.working_path.read_bytes() == before

    assert owner.undo_depth == 1

    assert window._tempo_pending is None


def test_failed_validation_preserves_document(
    workspace, window, owner
):
    preview(workspace)

    before = owner.working_path.read_bytes()

    with patch.object(
        main,
        "analyze_midi",
        side_effect=ValueError(
            "Rejected candidate"
        ),
    ):
        with patch.object(
            main.QMessageBox,
            "warning",
        ) as warning:
            assert not main.MainWindow._apply_tempo_transaction(
                window
            )

            warning.assert_called_once()

    assert owner.working_path.read_bytes() == before

    assert owner.revision == 0
    assert owner.undo_depth == 0
