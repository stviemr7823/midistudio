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

            select_controller(eq, 11)

            yield eq

            assert source.read_bytes() == original

    finally:

        view.close()
        view.deleteLater()


def select_controller(eq, controller):

    item = next(
        item
        for item in eq.view.canvas.event_map.events
        if item.event.message_type == "control_change"
        and item.event.value("control") == controller
    )

    eq.view._show_candidates((item,))
    eq.view.canvas.select_identity(item.identity)

    eq.item = item

    return item


def request(eq, value=75):

    return (
        eq.document,
        eq.view._source_fingerprint,
        eq.item,
        value,
    )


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


@pytest.mark.parametrize(
    "controller", tuple(EDITABLE_CONTROLLERS)
)
def test_supported_controller_field(
    equipment, controller
):

    eq = equipment

    select_controller(eq, controller)

    view = eq.view

    assert not view.controller_editor.isHidden()

    assert view.tempo_editor.isHidden()

    assert view.controller_value.value() == 90

    assert not view.controller_apply.isEnabled()

    view.controller_value.setValue(75)

    assert view.controller_apply.isEnabled()


def test_unsupported_controller_read_only(equipment):

    select_controller(equipment, 121)

    assert equipment.view.controller_editor.isHidden()

    assert not (
        equipment.view.controller_apply.isEnabled()
    )


def test_tempo_selection_hides_controller(equipment):

    view = equipment.view

    item = next(
        item for item in view.canvas.event_map.events
        if item.family == "tempo"
    )

    view._show_candidates((item,))
    view.canvas.select_identity(item.identity)

    assert view.controller_editor.isHidden()

    assert not view.tempo_editor.isHidden()


def test_edit_permission_shared(equipment):

    view = equipment.view

    view.controller_value.setValue(75)

    view.set_tempo_edit_allowed(False)

    assert not view.controller_value.isEnabled()

    assert not view.controller_apply.isEnabled()


def test_exact_controller_request(equipment):

    eq = equipment

    captured = []

    eq.view.controller_edit_requested.connect(
        captured.append
    )

    eq.view.controller_value.setValue(75)

    eq.view._request_controller_edit()

    assert captured == [request(eq)]


def test_unchanged_value_emits_nothing(equipment):

    captured = []

    equipment.view.controller_edit_requested.connect(
        captured.append
    )

    equipment.view._request_controller_edit()

    assert captured == []


def test_document_invalidation(equipment):

    view = equipment.view

    view.controller_value.setValue(75)

    view.invalidate_document(None)

    assert view.controller_editor.isHidden()

    assert not view.controller_apply.isEnabled()


def test_stale_request_rejected(
    equipment, monkeypatch
):

    eq = equipment
    window = harness(eq)

    monkeypatch.setattr(
        main.MainWindow,
        "_history_allowed",
        lambda self: True,
    )

    before = eq.owner.working_path.read_bytes()

    stale = (
        eq.document,
        "0" * 64,
        eq.item,
        75,
    )

    assert not main.MainWindow._edit_event_map_controller(
        window, stale
    )

    assert eq.owner.revision == 0

    assert eq.owner.working_path.read_bytes() == before


@pytest.mark.parametrize(
    "value", [-1, 128, 1.5, True]
)
def test_invalid_value_rejected(
    equipment, monkeypatch, value
):

    eq = equipment

    window = harness(eq)

    monkeypatch.setattr(
        main.MainWindow,
        "_history_allowed",
        lambda self: True,
    )

    assert not main.MainWindow._edit_event_map_controller(
        window, request(eq, value)
    )

    assert eq.owner.revision == 0


def test_edit_blocked_by_playback_policy(
    equipment, monkeypatch
):

    window = harness(equipment)

    monkeypatch.setattr(
        main.MainWindow,
        "_history_allowed",
        lambda self: False,
    )

    assert not main.MainWindow._edit_event_map_controller(
        window,
        request(equipment),
    )

    assert equipment.owner.revision == 0


@pytest.mark.parametrize(
    "controller", tuple(EDITABLE_CONTROLLERS)
)
def test_real_document_transaction(
    equipment, monkeypatch, controller
):

    eq = equipment

    target = select_controller(eq, controller)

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

    eq.view.controller_value.setValue(75)

    assert main.MainWindow._edit_event_map_controller(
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

    assert new.value("control") == controller
    assert new.value("value") == 75

    assert old.absolute_tick == new.absolute_tick

    assert old.channel == new.channel

    assert old.midi_port == new.midi_port

    assert eq.view.canvas.zoom == 4

    assert eq.view.canvas.selected_identity == (
        target.identity
    )

    assert eq.view.controller_value.value() == 75

    assert not eq.view.controller_apply.isEnabled()

    modified = eq.owner.working_path.read_bytes()

    assert eq.owner.undo()

    assert eq.owner.working_path.read_bytes() == (
        before_bytes
    )

    assert eq.owner.redo()

    assert eq.owner.working_path.read_bytes() == (
        modified
    )


def test_pan_and_sustain_hints(equipment):

    eq = equipment

    select_controller(eq, 10)

    eq.view.controller_value.setValue(64)

    assert eq.view.controller_hint.text() == (
        "Centered"
    )

    select_controller(eq, 64)

    eq.view.controller_value.setValue(0)

    assert eq.view.controller_hint.text() == (
        "Pedal off"
    )

    eq.view.controller_value.setValue(127)

    assert eq.view.controller_hint.text() == (
        "Pedal on"
    )
