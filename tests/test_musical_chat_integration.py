import hashlib
from types import SimpleNamespace
import pytest
from PySide6.QtWidgets import QApplication, QWidget
from midi_studio.ui.main_window import MainWindow


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def test_open_current_document_and_invalidate(app, tmp_path):
    path = tmp_path / 'working.mid'
    path.write_bytes(b'captured bytes')
    owner = SimpleNamespace(revision=1, fingerprint=hashlib.sha256(path.read_bytes()).hexdigest(),
                            working_path=path, source_path=tmp_path / 'original.mid')
    window = QWidget()
    window._working_midi = owner
    window._load_thread = None
    window.active_doc = object()
    try:
        MainWindow.show_musical_chat(window)
        dialog = window._musical_chat_dialog
        assert dialog._session._data == b'captured bytes'
        assert dialog._session._session is None
        MainWindow.show_musical_chat(window)
        assert window._musical_chat_dialog is dialog
        MainWindow._invalidate_musical_chat(window)
        assert not dialog._valid and not dialog.isVisible()
        assert dialog._session._closed
        path.write_bytes(b'new bytes')
        owner.revision += 1
        owner.fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
        MainWindow.show_musical_chat(window)
        assert window._musical_chat_dialog is not dialog
        assert window._musical_chat_dialog._session._data == b'new bytes'
    finally:
        MainWindow._invalidate_musical_chat(window)
        window.close()
