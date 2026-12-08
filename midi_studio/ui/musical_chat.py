"""Standalone Musical Chat dialog; caller owns document revision and session factory."""
import json
from midi_studio.inquiry.chat import ChatError
from PySide6.QtCore import QThread, Signal, Slot, Qt
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtWidgets import (QDialog, QLabel, QPlainTextEdit, QTextBrowser,
                               QPushButton, QVBoxLayout, QHBoxLayout)


class InquiryWorker(QThread):
    succeeded = Signal(str, object)
    failed = Signal(str)

    def __init__(self, session, revision, question, parent=None):
        super().__init__(parent)
        self.session, self.revision, self.question = session, revision, question

    def run(self):
        trace = []
        try:
            answer = self.session.ask(self.question, revision=self.revision, trace=trace)
            # Only evidence packets, not prompts or raw transport responses.
            packets = []
            for record in trace:
                payload = record.get('payload', {})
                previous = payload.get('previous') or {}
                packets = previous.get('evidence', []) + payload.get('retrieved', [])
            self.succeeded.emit(answer, packets)
        except Exception as exc:
            # Emit only fixed diagnostic labels, never exception text or payloads.
            known = {
                'Answer lacked requested evidence': 'Evidence required',
                'Invalid answer basis': 'Invalid answer basis',
                'Invalid model JSON': 'Invalid model response format',
                'Invalid model action': 'Invalid model action',
                'Rejected evidence request': 'Evidence request rejected',
                'Invalid action or retrieval limit reached': 'Invalid action or retrieval limit',
                'Conversation payload budget exceeded': 'Context budget exceeded',
                'Composition revision changed; start a new session': 'Composition changed',
                'Answer exceeds session budget': 'Answer budget exceeded',
                'Invalid response size': 'Response size invalid',
            }
            reason = known.get(str(exc), 'Inquiry protocol failure') if type(exc) is ChatError else (
                'Preparation or overview failed' if not trace else 'Model transport or inquiry execution failed')
            self.failed.emit(reason)


class MusicalChatDialog(QDialog):
    def __init__(self, session_factory, revision, title, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Musical Chat')
        self.resize(740, 560)
        self._factory = session_factory
        self._revision = revision
        self._session = session_factory()
        self._worker = None
        self._valid = True
        self._closing = False
        self._packets = []
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        heading = QLabel(); heading.setTextFormat(Qt.TextFormat.PlainText); heading.setText(title)
        header.addWidget(heading, 1)
        self.reset_button = QPushButton('New conversation')
        header.addWidget(self.reset_button)
        layout.addLayout(header)
        self.transcript = QTextBrowser()
        self.transcript.setOpenLinks(False)
        self.transcript.setOpenExternalLinks(False)
        layout.addWidget(self.transcript, 1)
        self.evidence_button = QPushButton('Analytical evidence')
        self.evidence_button.setCheckable(True)
        layout.addWidget(self.evidence_button)
        self.evidence = QPlainTextEdit(); self.evidence.setReadOnly(True); self.evidence.setMaximumHeight(170); self.evidence.hide()
        layout.addWidget(self.evidence)
        self.question = QPlainTextEdit(); self.question.setPlaceholderText('Ask about the composition…'); self.question.setMaximumHeight(95)
        layout.addWidget(self.question)
        footer = QHBoxLayout()
        self.status = QLabel('Ready')
        footer.addWidget(self.status, 1)
        self.send_button = QPushButton('Send')
        footer.addWidget(self.send_button)
        layout.addLayout(footer)
        self.send_button.clicked.connect(self.submit)
        self.question.textChanged.connect(self._controls)
        self.reset_button.clicked.connect(self.reset_conversation)
        self.evidence_button.toggled.connect(self.evidence.setVisible)
        self._controls()

    def _controls(self):
        idle = self._worker is None and self._valid and not self._closing
        q = self.question.toPlainText().strip()
        self.send_button.setEnabled(idle and bool(q) and len(q.encode()) <= 2000)
        self.reset_button.setEnabled(idle)
        self.question.setEnabled(idle)
        self.evidence_button.setEnabled(bool(self._packets))

    def _append(self, label, content, markdown=False):
        cursor = self.transcript.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(label + '\n')
        if markdown:
            # Qt's Markdown parser is useful, but never load model-supplied images/HTML.
            # Plain text for markup with resource references; formatting otherwise.
            if any(x in content for x in ('![', '<', '>')):
                cursor.insertText(content)
            else:
                document = QTextDocument()
                document.setMarkdown(content, QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML)
                from PySide6.QtGui import QTextDocumentFragment
                cursor.insertFragment(QTextDocumentFragment(document))
        else:
            cursor.insertText(content)
        cursor.insertText('\n\n')
        self.transcript.setTextCursor(cursor)
        self.transcript.ensureCursorVisible()

    @Slot()
    def submit(self):
        if not self.send_button.isEnabled():
            return
        question = self.question.toPlainText().strip()
        self._append('You', question)
        self.question.clear()
        worker = InquiryWorker(self._session, self._revision, question, self)
        self._worker = worker
        worker.succeeded.connect(self._success)
        worker.failed.connect(self._failure)
        worker.finished.connect(self._finished)
        self.status.setText('Examining composition…')
        self._controls()
        worker.start()

    @Slot(str, object)
    def _success(self, answer, packets):
        if not self._valid or self._closing:
            return
        self._append('Musical Chat', answer, True)
        self._packets = packets
        self.evidence.setPlainText(json.dumps(packets, ensure_ascii=False, indent=2))
        self.status.setText('Ready')

    @Slot(str)
    def _failure(self, reason):
        if self._valid and not self._closing:
            self.status.setText('Inquiry failed; no automatic retry.')
            self._append('Musical Chat', 'The inquiry could not be completed. ' + reason + '. You may try again.')

    @Slot()
    def _finished(self):
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.deleteLater()
        if not self._valid:
            self._session.invalidate()
        self._controls()
        if self._closing:
            self.reject()

    @Slot()
    def reset_conversation(self):
        if self._worker is not None or not self._valid:
            return
        try:
            replacement = self._factory()
        except Exception:
            self.status.setText('Unable to start a new conversation.')
            return
        self._session.invalidate()
        self._session = replacement
        self.transcript.clear(); self.evidence.clear(); self._packets = []
        self.evidence_button.setChecked(False)
        self.status.setText('Ready')
        self._controls()

    def invalidate(self):
        # Never mutate the session concurrently with its worker. Discard the UI result.
        self._valid = False
        self._packets = []
        self.evidence.clear(); self.transcript.clear()
        self.evidence_button.setChecked(False)
        self.status.setText('Composition changed. Open a new conversation.')
        if self._worker is None:
            self._session.invalidate()
        self._controls()

    def reject(self):
        if self._worker is not None:
            self._closing = True
            self.status.setText('Closing when the current inquiry finishes…')
            self._controls()
            return
        self._session.invalidate()
        super().reject()

    def closeEvent(self, event):
        if self._worker is not None:
            self.reject()
            event.ignore()
        else:
            self._session.invalidate()
            super().closeEvent(event)
