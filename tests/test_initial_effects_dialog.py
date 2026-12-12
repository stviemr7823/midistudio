import pytest
from PySide6.QtWidgets import QApplication
from midi_studio.ui.initial_effects_dialog import InitialEffectsDialog
from midi_studio.midi.inspection.controller_configuration import InitialEffects


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def test_absent_and_zero(app):
    dialog = InitialEffectsDialog(3, InitialEffects(None, 0))
    assert dialog.reverb.value() == -1
    assert dialog.chorus.value() == 0
    assert dialog.changes() == {}
    dialog.reverb.setValue(0)
    assert dialog.changes() == {'reverb': 0}
    dialog.chorus.setValue(35)
    assert dialog.changes() == {'reverb': 0, 'chorus': 35}
    dialog.reverb.setValue(-1)
    assert dialog.changes() == {'chorus': 35}
    dialog.close()


def test_channel_menu_has_no_effect_action(app):
    from midi_studio.ui.channel_panel import ChannelPanel
    panel = ChannelPanel()
    assert not any("Reverb" in a.text() for a in panel._rows[2].patch_menu.actions())
    panel.close()


def test_event_map_initial_effects(app, tmp_path, monkeypatch):
    from types import SimpleNamespace
    import mido
    from midi_studio.ui.event_map_view import EventMapView
    path = tmp_path / "sample.mid"
    midi = mido.MidiFile(type=0)
    track = midi.add_track()
    track.append(mido.Message("note_on", channel=2, note=60, velocity=80))
    track.append(mido.Message("note_off", channel=2, note=60, time=480))
    midi.save(path)
    view = EventMapView()
    seen = []
    view.initial_effects_requested.connect(seen.append)
    view.set_initial_effects_allowed(True)
    assert not view.initial_effects_button.isEnabled()
    document = SimpleNamespace(filepath=path, channels={2: SimpleNamespace(display_name="Violin")})
    view.invalidate_document(document)
    view.ensure_loaded()
    assert view.initial_effects_button.isEnabled()
    monkeypatch.setattr("midi_studio.ui.event_map_view.QInputDialog.getItem",
                        lambda *args: ("03 — Violin", True))
    view.initial_effects_button.click()
    assert seen == [2]
    view.set_initial_effects_allowed(False)
    assert not view.initial_effects_button.isEnabled()
    view._request_initial_effects()
    assert seen == [2]
    view.set_initial_effects_allowed(True)
    def expired(*args):
        view.invalidate_document(None)
        return "03 — Violin", True
    monkeypatch.setattr("midi_studio.ui.event_map_view.QInputDialog.getItem", expired)
    view.initial_effects_button.click()
    assert seen == [2]
    assert not view.initial_effects_button.isEnabled()
    view.close()
