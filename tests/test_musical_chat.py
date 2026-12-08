import time
import threading
import pytest
from PySide6.QtWidgets import QApplication
from midi_studio.ui.musical_chat import MusicalChatDialog

class Fake:
    def __init__(self, gate=None, fail=False):
        self.gate, self.fail = gate, fail
        self.calls = []
        self.closed = False
    def ask(self, question, *, revision, trace):
        self.calls.append((question, revision, threading.get_ident()))
        if self.gate is not None:
            assert self.gate.wait(3)
        if self.fail:
            raise RuntimeError('secret-token')
        trace.append({'payload': {'retrieved': [{'operation':'examine_harmony'}]}})
        return '**C minor**'
    def invalidate(self):
        self.closed = True

@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])

def until(app, predicate):
    end = time.monotonic() + 5
    while not predicate() and time.monotonic() < end:
        app.processEvents(); time.sleep(.005)
    assert predicate()

def start(dialog):
    dialog.question.setPlainText('What chord?')
    dialog.submit()

def test_no_call_and_threaded_answer(app):
    s = Fake(); d = MusicalChatDialog(lambda:s,'r1','Piece')
    assert not s.calls and not d.send_button.isEnabled()
    start(d); until(app, lambda:d._worker is None)
    assert s.calls[0][:2] == ('What chord?', 'r1')
    assert s.calls[0][2] != threading.get_ident()
    assert 'C minor' in d.transcript.toPlainText()
    assert 'examine_harmony' in d.evidence.toPlainText()
    assert d.evidence.isHidden()
    d.reject()

def test_busy_and_invalidation(app):
    gate=threading.Event(); s=Fake(gate); d=MusicalChatDialog(lambda:s,'r1','Piece')
    try:
        start(d); assert not d.send_button.isEnabled() and not d.reset_button.isEnabled()
        d.submit(); d.invalidate()
    finally:
        gate.set(); until(app,lambda:d._worker is None)
    assert len(s.calls)==1 and s.closed
    assert 'C minor' not in d.transcript.toPlainText()
    assert not d.send_button.isEnabled()
    d.reject()

def test_failure_is_sanitized(app):
    s=Fake(fail=True); d=MusicalChatDialog(lambda:s,'r1','Piece')
    start(d); until(app,lambda:d._worker is None)
    assert 'failed' in d.status.text() and 'secret-token' not in d.transcript.toPlainText()
    assert len(s.calls)==1
    assert 'Preparation or overview failed' in d.transcript.toPlainText()
    d.reject()

def test_reset(app):
    sessions=[]
    def factory():
        s=Fake(); sessions.append(s); return s
    d=MusicalChatDialog(factory,'r1','Piece')
    start(d); until(app,lambda:d._worker is None)
    d.reset_conversation()
    assert len(sessions)==2 and sessions[0].closed and not sessions[1].calls
    assert not d.transcript.toPlainText() and not d.evidence.toPlainText()
    d.reject()

def test_close_during_inference(app):
    gate=threading.Event(); s=Fake(gate); d=MusicalChatDialog(lambda:s,'r1','Piece')
    try:
        start(d); d.reject(); assert d._worker is not None and d._closing
    finally:
        gate.set(); until(app,lambda:d._worker is None)
    assert s.closed and 'C minor' not in d.transcript.toPlainText()

def test_question_budget(app):
    s=Fake(); d=MusicalChatDialog(lambda:s,'r1','Piece')
    d.question.setPlainText('é'*1001)
    assert not d.send_button.isEnabled()
    d.submit(); assert not s.calls
    d.reject()


def test_protocol_failure_diagnostic(app):
    from midi_studio.inquiry.chat import ChatError
    class Failed(Fake):
        def ask(self, *args, **kwargs):
            raise ChatError('Answer lacked requested evidence')
    d=MusicalChatDialog(Failed,'r1','Piece')
    start(d); until(app,lambda:d._worker is None)
    assert 'Evidence required' in d.transcript.toPlainText()
    d.reject()


def test_shared_inert_markdown(app):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QTextDocument
    from midi_studio.ui.safe_markdown import InertMarkdownDocument
    d = MusicalChatDialog(Fake, 'r1', 'Piece')
    try:
        d._append('Musical Chat', '**B♭ minor**\n\n![remote](https://example.invalid/x.png)\n\n![local](file:///etc/passwd)\n\n[Link](https://example.invalid/)\n\n<script>sentinel</script>', True)
        doc = d.transcript.document()
        assert isinstance(doc, InertMarkdownDocument)
        html = doc.toHtml().lower()
        assert '<img' not in html and 'href=' not in html and '<script' not in html
        assert doc.toPlainText().count('[Image omitted]') == 2
        assert 'B♭ minor' in doc.toPlainText()
        assert 'font-weight:' in html
        assert doc.loadResource(QTextDocument.ResourceType.ImageResource, QUrl('file:///etc/passwd')) is None
        assert not d.transcript.openLinks() and not d.transcript.openExternalLinks()
    finally:
        d.reject()


def test_markdown_failure_falls_back_to_plain_text(app, monkeypatch):
    def fail(*args):
        raise RuntimeError('Formatting failed')
    monkeypatch.setattr('midi_studio.ui.musical_chat.render_markdown', fail)
    d = MusicalChatDialog(Fake, 'r1', 'Piece')
    try:
        d._append('Musical Chat', '**C minor**', True)
        assert '**C minor**' in d.transcript.toPlainText()
    finally:
        d.reject()
