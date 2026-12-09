"""Offline GUI tests for trusted notation resources."""
from PySide6.QtCore import QUrl
from PySide6.QtGui import QTextDocument
from midi_studio.inquiry.notation import NotationAttachment
from midi_studio.ui.notation_demo import examples
from midi_studio.ui.musical_chat import MusicalChatDialog
from test_musical_chat import Fake, app, start, until


def images(doc):
    result = []
    block = doc.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            fmt = it.fragment().charFormat()
            if fmt.isImageFormat():
                result.append(fmt.toImageFormat())
            it += 1
        block = block.next()
    return result


def test_trusted_notation_and_reset(app):
    class Session(Fake):
        attachments = (NotationAttachment('notation_passage', examples()[0]),)
    d = MusicalChatDialog(Session, 'r1', 'Piece')
    try:
        start(d); until(app, lambda: d._worker is None)
        doc = d.transcript.document()
        found = images(doc)
        assert len(found) == 1
        name = found[0].name()
        assert name.startswith('notation:/')
        assert not doc.resource(QTextDocument.ResourceType.ImageResource, QUrl(name)).isNull()
        assert 'C minor' in doc.toPlainText()
        d._append('Musical Chat', '![fake](' + name + ')', True)
        assert len(images(doc)) == 1
        assert '[Image omitted]' in doc.toPlainText()
        start(d); until(app, lambda: d._worker is None)
        assert len(images(doc)) == 2
        d.reset_conversation()
        assert not images(d.transcript.document())
        assert d.transcript.document().resource(QTextDocument.ResourceType.ImageResource, QUrl(name)) is None
    finally:
        d.reject()


def test_render_failure_keeps_answer(app, monkeypatch):
    class Session(Fake):
        attachments = (object(),)
    d = MusicalChatDialog(Session, 'r1', 'Piece')
    try:
        def fail(*args):
            raise RuntimeError('private detail')
        monkeypatch.setattr(d, '_append_notation', fail)
        start(d); until(app, lambda: d._worker is None)
        text = d.transcript.toPlainText()
        assert 'C minor' in text and 'Musical illustration unavailable' in text
        assert 'private detail' not in text
    finally:
        d.reject()
