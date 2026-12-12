from types import SimpleNamespace
import mido
from PySide6.QtWidgets import QInputDialog, QMessageBox
from test_event_map_controller_transaction import app, equipment, harness, select_controller
from midi_studio.ui import main_window as main
from midi_studio.midi.inspection.inventory import inspect_midi, iter_events


def test_delete_request_lock(equipment):
    view = equipment.view
    seen = []
    view.controller_delete_requested.connect(seen.append)
    assert view.controller_delete.isEnabled()
    view.controller_delete.click()
    assert seen == [(equipment.document, view._source_fingerprint, equipment.item)]
    view.set_tempo_edit_allowed(False)
    view._request_controller_delete()
    assert len(seen) == 1 and not view.controller_delete.isEnabled()


def test_insert_delete_transactions(equipment, monkeypatch):
    eq = equipment
    window = harness(eq)
    monkeypatch.setattr(main.MainWindow, '_history_allowed', lambda self: True)
    monkeypatch.setattr(main, '_prepare_transaction_document', lambda path, owner, stack: SimpleNamespace(filepath=owner.working_path))
    monkeypatch.setattr(main.MainWindow, '_cancel_dynamics_transaction', lambda self: None)
    def refresh(window, owner, doc, tick, **kwargs):
        window.active_doc = doc
        eq.view.invalidate_document(doc)
    monkeypatch.setattr(main.MainWindow, '_refresh_after_transaction', refresh)
    from midi_studio.ui import controller_insert_dialog
    monkeypatch.setattr(controller_insert_dialog, 'request_controller_insert',
                        lambda *args: (91, 1200, 44))
    before = inspect_midi(mido.MidiFile(str(eq.owner.working_path)))
    route = next(lane.route for lane in eq.view.canvas.event_map.lanes if lane.route is not None)
    req = (eq.document, eq.view._source_fingerprint, route, 1200)
    assert main.MainWindow._change_event_map_controller(window, req, inserting=True)
    assert eq.owner.revision == 1
    item = next(i for i in eq.view.canvas.event_map.events if i.tick == 1200 and i.family == 'reverb')
    eq.view._show_candidates((item,))
    eq.view.canvas.select_identity(item.identity)
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.StandardButton.Yes)
    req = (window.active_doc, eq.view._source_fingerprint, item)
    assert main.MainWindow._change_event_map_controller(window, req, inserting=False)
    assert eq.owner.revision == 2
    assert inspect_midi(mido.MidiFile(str(eq.owner.working_path))) == before


def test_consolidated_dialog_exact_position(equipment):
    from midi_studio.ui.controller_insert_dialog import ControllerInsertDialog
    from midi_studio.midi.inspection.controller_edit import EDITABLE_CONTROLLERS
    dialog = ControllerInsertDialog(None, equipment.view.canvas.event_map, 480, 0, 1201, EDITABLE_CONTROLLERS)
    try:
        assert dialog.selection()[1] == 1201
        dialog.controller.setCurrentIndex(dialog.controller.findData(91))
        dialog.value.setValue(44)
        assert dialog.selection() == (91, 1201, 44)
        dialog.measure.setValue(1)
        dialog.beat.setCurrentIndex(0)
        dialog.offset.setValue(0)
        assert dialog.selection() == (91, 0, 44)
    finally:
        dialog.close()
