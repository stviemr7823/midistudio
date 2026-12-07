from types import SimpleNamespace
from unittest.mock import Mock

import mido
import pytest

from PySide6.QtWidgets import QApplication

from midi_studio.midi.working_copy import WorkingMidi

from midi_studio.midi.inspection.controller_edit import (
    EDITABLE_CONTROLLERS,
)

from midi_studio.midi.inspection.inventory import (
    inspect_midi,
    iter_events,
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
    ])

    for controller in EDITABLE_CONTROLLERS:

        track.append(
            mido.Message(
                "control_change",
                control=controller,
                value=90,
                time=60,
            )
        )

    track.extend([
        mido.Message(
            "control_change",
            control=121,
            value=0,
        ),
        mido.Message(
            "note_off",
            note=60,
            time=120,
        ),
        mido.MetaMessage(
            "end_of_track",
            time=3360,
        ),
    ])

    midi.save(str(path))


@pytest.fixture(scope="module")
def app():

    return QApplication.instance() or QApplication([])


@pytest.fixture
def equipment(app, tmp_path):

    source = tmp_path / "source.mid"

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

            eq = SimpleNamespace(
                view=view,
                owner=owner,
                source=source,
                document=document,
            )

            select_program(eq)

            yield eq

            assert source.read_bytes() == original

    finally:

        view.close()
        view.deleteLater()


def select_program(eq):
    item = next(item for item in eq.view.canvas.event_map.events
                if item.family == "program")
    eq.view._show_candidates((item,))
    eq.view.canvas.select_identity(item.identity)
    eq.item = item
    return item


def request(eq, value=41):
    return eq.document, eq.view._source_fingerprint, eq.item, value


def harness(eq):

    return SimpleNamespace(
        _working_midi=eq.owner,
        active_doc=eq.document,
        _tempo_pending=None,
        _contour_source=None,
        _dynamics_pending=None,
        _dynamics_draw_source=None,
        sf_stack=None,
        live_player=SimpleNamespace(
            current_tick=lambda: 0,
        ),
        viewport_tabs=SimpleNamespace(
            performance_window=SimpleNamespace(
                event_map_view=eq.view,
            ),
        ),
    )


def test_program_field(equipment):
    view = equipment.view
    assert not view.program_editor.isHidden()
    assert view.program_value.count() == 128
    assert view.program_value.currentData() == 40
    assert not view.program_apply.isEnabled()
    view.program_value.setCurrentIndex(41)
    assert view.program_apply.isEnabled()
    view.set_tempo_edit_allowed(False)
    assert not view.program_apply.isEnabled()


def test_program_request(equipment):
    eq = equipment
    captured = []
    eq.view.program_edit_requested.connect(captured.append)
    eq.view._request_program_edit()
    assert not captured
    eq.view.program_value.setCurrentIndex(41)
    eq.view._request_program_edit()
    assert captured == [request(eq)]


def test_program_hidden_for_controller(equipment):
    view = equipment.view
    item = next(item for item in view.canvas.event_map.events
                if item.family == "volume")
    view._show_candidates((item,))
    view.canvas.select_identity(item.identity)
    assert view.program_editor.isHidden()
    assert not view.controller_editor.isHidden()


@pytest.mark.parametrize("value", [0, 41, 127])
def test_program_exact_edit(equipment, value):
    from midi_studio.midi.inspection.program_edit import (
        plan_program_edit, apply_program_edit, expected_program_inventory,
    )
    eq = equipment
    midi = mido.MidiFile(str(eq.owner.working_path))
    before = inspect_midi(midi)
    plan = plan_program_edit(midi, eq.item.event, value)
    assert inspect_midi(midi) == before
    assert apply_program_edit(midi, plan)
    after = inspect_midi(midi)
    assert after == expected_program_inventory(plan)
    changed = [(a,b) for a,b in zip(iter_events(before), iter_events(after)) if a != b]
    assert len(changed) == 1
    assert changed[0][1].value("program") == value


@pytest.mark.parametrize("value", [-1, 128, True, 1.5])
def test_invalid_program(equipment, value):
    from midi_studio.midi.inspection.program_edit import plan_program_edit
    midi = mido.MidiFile(str(equipment.owner.working_path))
    with pytest.raises(ValueError):
        plan_program_edit(midi, equipment.item.event, value)


def test_bank_preservation():
    from midi_studio.midi.inspection.program_edit import plan_program_edit, apply_program_edit
    midi = mido.MidiFile(type=0)
    track = midi.add_track()
    track.extend([mido.Message("control_change", control=0, value=8),
                  mido.Message("control_change", control=32, value=3),
                  mido.Message("program_change", program=40, time=120)])
    before = [msg.copy() for msg in track]
    target = list(iter_events(inspect_midi(midi)))[2]
    assert apply_program_edit(midi, plan_program_edit(midi, target, 41))
    assert list(track[:2]) == before[:2]
    assert track[2] == before[2].copy(program=41)


def test_real_document_transaction(
    equipment, monkeypatch
):

    eq = equipment

    target = select_program(eq)

    window = harness(eq)

    monkeypatch.setattr(
        main.MainWindow,
        "_history_allowed",
        lambda self: True,
    )

    # Substitute only application presentation
    # and playback preparation. The actual
    # WorkingMidi transaction is not mocked.

    def analyze(candidate, **kwargs):

        return SimpleNamespace()

    monkeypatch.setattr(
        main, "analyze_midi", analyze
    )

    monkeypatch.setattr(
        main, "to_brief", lambda doc: ""
    )

    refresh_calls = []

    def refresh(window, owner, doc, tick, **kwargs):

        refresh_calls.append((
            owner, tick, kwargs
        ))

        window.active_doc = doc

        eq.view.invalidate_document(doc)

    monkeypatch.setattr(
        main.MainWindow,
        "_refresh_after_transaction",
        refresh,
    )

    before_bytes = eq.owner.working_path.read_bytes()

    before = inspect_midi(
        mido.MidiFile(
            str(eq.owner.working_path)
        )
    )

    eq.view.canvas.set_zoom(4)

    eq.view.program_value.setCurrentIndex(41)

    assert main.MainWindow._edit_event_map_program(
        window, request(eq)
    )

    assert eq.owner.revision == 1
    assert eq.owner.can_undo

    assert len(refresh_calls) == 1

    after = inspect_midi(
        mido.MidiFile(
            str(eq.owner.working_path)
        )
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

    assert old.identity == target.identity
    assert new.identity == target.identity

    assert new.value("program") == 41

    assert old.absolute_tick == new.absolute_tick

    assert old.channel == new.channel

    assert old.midi_port == new.midi_port

    assert eq.view.canvas.zoom == 4

    assert eq.view.canvas.selected_identity == (
        target.identity
    )

    assert eq.view.program_value.currentData() == 41

    assert not eq.view.program_apply.isEnabled()

    modified = eq.owner.working_path.read_bytes()

    assert eq.owner.undo()

    assert eq.owner.working_path.read_bytes() == (
        before_bytes
    )

    assert eq.owner.redo()

    assert eq.owner.working_path.read_bytes() == (
        modified
    )


