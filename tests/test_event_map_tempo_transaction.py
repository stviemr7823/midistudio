from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import mido
import pytest

from PySide6.QtWidgets import QApplication

from midi_studio.midi.working_copy import WorkingMidi

from midi_studio.midi.tempo_points import (
    apply_tempo_point_plan,
    explicit_tempo_points,
)

from midi_studio.ui.event_map_view import EventMapView

from midi_studio.ui import main_window as main


def specimen(path):

    midi = mido.MidiFile(
        type=0,
        ticks_per_beat=480,
    )

    track = midi.add_track()

    track.extend([
        mido.MetaMessage(
            "set_tempo", tempo=500000
        ),
        mido.Message(
            "program_change", program=40
        ),
        mido.Message(
            "note_on", note=60, velocity=80
        ),
        mido.Message(
            "note_off", note=60, time=480
        ),
        mido.MetaMessage(
            "set_tempo",
            tempo=600000,
            time=1440,
        ),
        mido.Message(
            "control_change",
            control=11,
            value=96,
        ),
        mido.MetaMessage(
            "end_of_track", time=1920
        ),
    ])

    midi.save(str(path))


@pytest.fixture(scope="module")
def app():

    return QApplication.instance() or QApplication([])


@pytest.fixture
def equipment(app, tmp_path):

    source = tmp_path / "original.mid"

    specimen(source)

    original = source.read_bytes()

    view = EventMapView()

    try:

        with WorkingMidi(source) as owner:

            document = SimpleNamespace(
                filepath=owner.working_path
            )

            view.invalidate_document(document)
            view.ensure_loaded()

            view.set_tempo_edit_allowed(True)

            item = next(
                item for item in view.canvas.event_map.events

                if item.family == "tempo"
                and item.tick == 1920
            )

            view._show_candidates((item,))

            view.canvas.select_identity(
                item.identity
            )

            yield SimpleNamespace(
                source=source,
                original=original,
                owner=owner,
                document=document,
                view=view,
                item=item,
            )

            assert source.read_bytes() == original

    finally:

        view.close()
        view.deleteLater()


def request(eq, bpm=80):

    return (
        eq.document,
        eq.view._source_fingerprint,
        eq.item,
        bpm,
    )


def harness(eq):

    return SimpleNamespace(
        _working_midi=eq.owner,
        active_doc=eq.document,
        _tempo_pending=None,
        viewport_tabs=SimpleNamespace(
            performance_window=SimpleNamespace(
                event_map_view=eq.view,
            )
        ),
    )


def test_selected_tempo_populates_field(equipment):

    eq = equipment

    assert eq.view.tempo_bpm.value() == 100

    assert not eq.view.tempo_editor.isHidden()

    assert not eq.view.tempo_apply.isEnabled()


def test_changed_bpm_enables_apply(equipment):

    view = equipment.view

    view.tempo_bpm.setValue(80)

    assert view.tempo_apply.isEnabled()


def test_read_only_when_editing_unavailable(equipment):

    view = equipment.view

    view.tempo_bpm.setValue(80)

    view.set_tempo_edit_allowed(False)

    assert not view.tempo_bpm.isEnabled()

    assert not view.tempo_apply.isEnabled()


def test_request_contains_exact_source(equipment):

    eq = equipment

    captured = []

    eq.view.tempo_edit_requested.connect(
        captured.append
    )

    eq.view.tempo_bpm.setValue(80)

    eq.view._request_tempo_edit()

    assert len(captured) == 1

    document, fingerprint, item, bpm = captured[0]

    assert document is eq.document
    assert fingerprint == eq.owner.fingerprint
    assert item.identity == eq.item.identity
    assert bpm == 80


def test_unchanged_value_emits_nothing(equipment):

    captured = []

    equipment.view.tempo_edit_requested.connect(
        captured.append
    )

    equipment.view._request_tempo_edit()

    assert captured == []


def test_non_tempo_selection_hides_editor(equipment):

    view = equipment.view

    item = next(
        item for item in view.canvas.event_map.events
        if item.family == "program"
    )

    view.canvas.select_identity(
        item.identity
    )

    assert view.tempo_editor.isHidden()


def test_candidate_selector_synchronized(equipment):

    eq = equipment

    first = next(
        item for item in eq.view.canvas.event_map.events
        if item.family == "tempo"
        and item.tick == 0
    )

    eq.view._show_candidates((
        first, eq.item
    ))

    eq.view.canvas.select_identity(
        eq.item.identity
    )

    assert tuple(
        eq.view.event_candidates.currentData()
    ) == eq.item.identity


def test_document_invalidation_disables_editor(equipment):

    view = equipment.view

    view.tempo_bpm.setValue(80)

    view.invalidate_document(None)

    assert not view.tempo_apply.isEnabled()

    assert view._source_fingerprint is None


def test_stale_fingerprint_rejected(
    equipment, monkeypatch
):

    eq = equipment

    window = harness(eq)

    monkeypatch.setattr(
        main.MainWindow,
        "_history_allowed",
        lambda self: True,
    )

    apply = Mock()

    monkeypatch.setattr(
        main.MainWindow,
        "_apply_tempo_transaction",
        apply,
    )

    stale = (
        eq.document,
        "0" * 64,
        eq.item,
        80,
    )

    assert not main.MainWindow._edit_event_map_tempo(
        window, stale
    )

    apply.assert_not_called()

    assert eq.owner.revision == 0


def test_wrong_document_rejected(
    equipment, monkeypatch
):

    eq = equipment

    window = harness(eq)

    monkeypatch.setattr(
        main.MainWindow,
        "_history_allowed",
        lambda self: True,
    )

    apply = Mock()

    monkeypatch.setattr(
        main.MainWindow,
        "_apply_tempo_transaction",
        apply,
    )

    invalid = (
        SimpleNamespace(
            filepath=eq.owner.working_path
        ),
        eq.owner.fingerprint,
        eq.item,
        80,
    )

    assert not main.MainWindow._edit_event_map_tempo(
        window, invalid
    )

    apply.assert_not_called()


@pytest.mark.parametrize(
    "bpm", [0, 401, float("nan")]
)
def test_invalid_tempo_rejected(
    equipment, monkeypatch, bpm
):

    window = harness(equipment)

    monkeypatch.setattr(
        main.MainWindow,
        "_history_allowed",
        lambda self: True,
    )

    apply = Mock()

    monkeypatch.setattr(
        main.MainWindow,
        "_apply_tempo_transaction",
        apply,
    )

    assert not main.MainWindow._edit_event_map_tempo(
        window,
        request(equipment, bpm),
    )

    apply.assert_not_called()


def test_shared_transaction_request(
    equipment, monkeypatch
):

    eq = equipment

    window = harness(eq)

    monkeypatch.setattr(
        main.MainWindow,
        "_history_allowed",
        lambda self: True,
    )

    captured = []

    def apply(window):

        captured.append(
            window._tempo_pending
        )

        return False

    monkeypatch.setattr(
        main.MainWindow,
        "_apply_tempo_transaction",
        apply,
    )

    main.MainWindow._edit_event_map_tempo(
        window,
        request(eq),
    )

    assert len(captured) == 1

    owner, revision, fingerprint, selection, plan, label = (
        captured[0]
    )

    assert owner is eq.owner
    assert revision == eq.owner.revision
    assert fingerprint == eq.owner.fingerprint
    assert selection is None
    assert plan.new_tick == 1920
    assert plan.new_tempo == 750000
    assert label == "Edit Tempo Event"


def test_real_working_document_edit_undo_redo(
    equipment, monkeypatch
):

    eq = equipment

    window = harness(eq)

    before = eq.owner.working_path.read_bytes()

    monkeypatch.setattr(
        main.MainWindow,
        "_history_allowed",
        lambda self: True,
    )

    def apply(window):

        owner, revision, fingerprint, _, plan, label = (
            window._tempo_pending
        )

        assert revision == owner.revision
        assert fingerprint == owner.fingerprint

        changed = owner.edit(
            lambda midi: apply_tempo_point_plan(
                midi, plan
            ),
            label=label,
        )

        window._tempo_pending = None

        return changed

    monkeypatch.setattr(
        main.MainWindow,
        "_apply_tempo_transaction",
        apply,
    )

    eq.view.canvas.set_zoom(4)

    assert main.MainWindow._edit_event_map_tempo(
        window,
        request(eq),
    )

    assert eq.owner.revision == 1
    assert eq.owner.can_undo

    points = explicit_tempo_points(
        mido.MidiFile(str(eq.owner.working_path))
    )

    assert points[1].tick == 1920
    assert points[1].tempo == 750000

    assert eq.view.canvas.zoom == 4

    assert eq.view.tempo_bpm.value() == 80

    assert (
        eq.view.canvas.selected_identity
        == eq.item.identity
    )

    modified = eq.owner.working_path.read_bytes()

    assert modified != before

    assert eq.owner.undo()

    assert eq.owner.working_path.read_bytes() == before

    assert eq.owner.redo()

    assert eq.owner.working_path.read_bytes() == modified


def test_rounded_display_is_not_an_edit(equipment):

    eq = equipment

    # Use an encoded tempo that cannot be represented
    # exactly by a two-decimal BPM field.
    midi = mido.MidiFile(
        str(eq.owner.working_path)
    )

    midi.tracks[0][4].tempo = 857142

    with eq.owner.working_path.open("wb") as stream:
        midi.save(file=stream)

    eq.view.invalidate_document(eq.document)
    eq.view.ensure_loaded()

    item = next(
        item for item in eq.view.canvas.event_map.events
        if item.family == "tempo"
        and item.tick == 1920
    )

    eq.view._show_candidates((item,))

    eq.view.canvas.select_identity(
        item.identity
    )

    assert eq.view.tempo_bpm.decimals() == 2

    assert eq.view.tempo_bpm.value() == 70.0

    assert item.event.value("tempo") == 857142

    assert not eq.view.tempo_apply.isEnabled()

    captured = []

    eq.view.tempo_edit_requested.connect(
        captured.append
    )

    before = eq.owner.working_path.read_bytes()

    eq.view._request_tempo_edit()

    assert captured == []

    assert eq.owner.working_path.read_bytes() == before


def test_return_to_displayed_value_is_not_edit(equipment):

    view = equipment.view

    original = view.tempo_bpm.value()

    view.tempo_bpm.setValue(original + 5)

    assert view.tempo_apply.isEnabled()

    view.tempo_bpm.setValue(original)

    assert not view.tempo_apply.isEnabled()


def test_technical_details_collapsed_by_default(equipment):

    view = equipment.view

    assert view.event_properties.isHidden()

    assert not view.details_toggle.isChecked()

    assert not view.details_toggle.isHidden()


def test_technical_details_expand_and_collapse(equipment):

    view = equipment.view

    view.details_toggle.setChecked(True)

    assert not view.event_properties.isHidden()

    assert "Raw tempo:" in (
        view.event_properties.toPlainText()
    )

    view.details_toggle.setChecked(False)

    assert view.event_properties.isHidden()


def test_single_candidate_selector_hidden(equipment):

    view = equipment.view

    assert view.event_candidates.isHidden()

    assert "Tempo" in view.event_heading.text()


def test_multiple_candidate_selector_available(equipment):

    eq = equipment

    first = next(
        item for item in eq.view.canvas.event_map.events
        if item.family == "tempo"
        and item.tick == 0
    )

    eq.view._show_candidates((
        first, eq.item
    ))

    assert not eq.view.event_candidates.isHidden()

    eq.view.canvas.select_identity(
        eq.item.identity
    )

    assert tuple(
        eq.view.event_candidates.currentData()
    ) == eq.item.identity


def test_details_collapse_on_new_selection(equipment):

    view = equipment.view

    view.details_toggle.setChecked(True)

    assert not view.event_properties.isHidden()

    item = next(
        item for item in view.canvas.event_map.events
        if item.family == "program"
    )

    view._show_candidates((item,))

    view.canvas.select_identity(item.identity)

    assert view.event_properties.isHidden()

    assert not view.details_toggle.isChecked()

    assert view.tempo_editor.isHidden()


def test_history_buttons_retain_short_labels(app):

    from midi_studio.ui.performance_window import (
        PerformanceWindow,
    )

    window = PerformanceWindow()

    try:

        window.set_history_state(
            True,
            False,
            "Undo Edit Tempo Event",
            "Redo",
        )

        assert window.undo_act.text() == "Undo"
        assert window.redo_act.text() == "Redo"

        assert (
            window.undo_act.toolTip()
            == "Undo Edit Tempo Event"
        )

        assert window.undo_act.isEnabled()
        assert not window.redo_act.isEnabled()

        window.set_history_state(
            False,
            True,
            "Undo",
            "Redo Edit Tempo Event",
        )

        assert window.undo_act.text() == "Undo"
        assert window.redo_act.text() == "Redo"

        assert (
            window.redo_act.toolTip()
            == "Redo Edit Tempo Event"
        )

    finally:

        window.hide()
        window.deleteLater()
