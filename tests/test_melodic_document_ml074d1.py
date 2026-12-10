import hashlib
import json
from types import SimpleNamespace
import pytest
from midi_studio.inquiry import document
from midi_studio.inquiry.session import InquirySession
from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine.melodic_compact_service import CompactMelodicService
from test_melodic_service_ml072b2 import midi

@pytest.mark.parametrize("mode", ["ready", "missing", "incompatible"])
def test_document_melodic_session(tmp_path, monkeypatch, mode):
    data = midi()
    snap = CompactMelodicService(EvidenceStore(tmp_path / "test.sqlite3")).get_or_analyze(data)
    selected = snap if mode == "ready" else None if mode == "missing" else SimpleNamespace(source_id="0"*64)
    s = document.DocumentSession(data, "revision", melodic_snapshot=selected)
    original = InquirySession.ask
    calls = []
    def infer(payload, *, instructions):
        calls.append(json.loads(payload))
        assert "list_motives" in instructions and "motive_occurrences" in instructions
        if len(calls) == 1:
            return json.dumps({"request":{"operation":"melodic_overview","arguments":{}}})
        evidence = calls[-1]["retrieved"][0]["evidence"]
        assert evidence["status"] == ("ready" if mode == "ready" else "unavailable")
        if mode == "ready":
            assert evidence["analysis_id"] == snap.analysis_id
        return json.dumps({"answer":"Evidence checked.","basis":"evidence"})
    def ask(self, question, **kw):
        return original(self, question, infer=infer, **kw)
    monkeypatch.setattr(InquirySession, "ask", ask)
    assert s.ask("What melodic evidence is available?", revision="revision", trace=[]) == "Evidence checked."
    assert len(calls) == 2
    s.invalidate()
    assert s._melodic_snapshot is None
    with pytest.raises(ValueError):
        s.ask("Again?", revision="revision", trace=[])

def test_window_captures_current_snapshot(tmp_path):
    from PySide6.QtWidgets import QApplication, QWidget
    from midi_studio.ui.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    data = midi()
    path = tmp_path / "working.mid"
    path.write_bytes(data)
    owner = SimpleNamespace(revision=1, fingerprint=hashlib.sha256(data).hexdigest(), working_path=path, source_path=path)
    snap = SimpleNamespace(source_id=owner.fingerprint)
    window = QWidget()
    window._working_midi = owner
    window._load_thread = None
    window.active_doc = object()
    window._melodic_binding = SimpleNamespace(document=owner, current=snap)
    try:
        MainWindow.show_musical_chat(window)
        assert window._musical_chat_dialog._session._melodic_snapshot is snap
        MainWindow._invalidate_musical_chat(window)
        assert window._musical_chat_dialog._session._melodic_snapshot is None
    finally:
        MainWindow._invalidate_musical_chat(window)
        window.close()
