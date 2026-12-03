"""Minimal presentation of persistent musical analysis."""

from pathlib import Path

from PySide6.QtCore import QStandardPaths, QThread
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine.theory_pipeline import publish_theory
from midi_studio.engine.theory_report import (
    PRESENTATION_VERSION, recover_report_evidence, render_theory_report,
)


def default_database():
    location = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.CacheLocation
    )

    if not location:
        raise RuntimeError(
            "Application cache directory unavailable"
        )

    return Path(location) / "musical-evidence.sqlite3"


def load_analysis_context(path, database):
    """Return current presentation while preserving immutable evidence."""

    store = EvidenceStore(database)

    analysis_id, reused = publish_theory(
        store, Path(path)
    )

    # This is an explicitly selected report rather than
    # an unrestricted evidence retrieval operation.
    record = store.record(
        analysis_id,
        "theory-report",
        max_payload_bytes=8 * 1024 * 1024,
    )

    if record is None:
        raise RuntimeError(
            "Published analysis contains no theory report"
        )

    text = record.payload.get("text")

    if not isinstance(text, str) or not text.strip():
        raise RuntimeError(
            "Published theory report is empty"
        )

    if record.payload.get("presentation_version") != PRESENTATION_VERSION:
        text = render_theory_report(
            recover_report_evidence(store.iter_records(analysis_id))
        )

    return text, reused


class _ContextWorker(QThread):
    """One bounded background publication operation."""

    def __init__(self, path, database, parent=None):
        super().__init__(parent)

        self.path = Path(path)
        self.database = Path(database)

        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = load_analysis_context(
                self.path,
                self.database,
            )

        except Exception as exc:
            self.error = (
                f"{type(exc).__name__}: {exc}"
            )


class AnalysisContextDialog(QDialog):

    def __init__(
        self,
        path,
        parent=None,
        *,
        database=None,
    ):
        super().__init__(parent)

        self.path = Path(path)

        self.database = (
            Path(database)
            if database is not None
            else default_database()
        )

        self.setWindowTitle("Analysis Context")
        self.setModal(True)
        self.resize(840, 620)

        self._busy = True
        self._report_text = None

        layout = QVBoxLayout(self)

        self.source_label = QLabel(self.path.name)
        layout.addWidget(self.source_label)

        self.status_label = QLabel(
            "Generating or retrieving analysis..."
        )

        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        layout.addWidget(self.progress)

        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setPlaceholderText(
            "Analysis context will appear here."
        )

        layout.addWidget(self.text, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()

        self.copy_btn = QPushButton("Copy Text")
        self.copy_btn.setEnabled(False)
        self.copy_btn.clicked.connect(self.copy_text)

        buttons.addWidget(self.copy_btn)

        self.close_btn = QPushButton("Close")
        self.close_btn.setEnabled(False)
        self.close_btn.clicked.connect(self.accept)

        buttons.addWidget(self.close_btn)
        layout.addLayout(buttons)

        self.worker = _ContextWorker(
            self.path,
            self.database,
            self,
        )

        self.worker.finished.connect(
            self._analysis_finished
        )

        self.worker.start()

    def _analysis_finished(self):
        self._busy = False

        self.progress.hide()
        self.close_btn.setEnabled(True)

        if self.worker.error is not None:
            self.status_label.setText(
                "Analysis failed."
            )

            self.text.setPlainText(
                self.worker.error
            )
            return

        text, reused = self.worker.result

        self._report_text = text
        self.text.setPlainText(text)

        self.status_label.setText(
            "Retrieved from persistent cache."
            if reused
            else "Analysis complete."
        )

        self.copy_btn.setEnabled(True)

    def copy_text(self):
        if self._report_text is not None:

            # Preserve the displayed report exactly,
            # including its final newline.
            QApplication.clipboard().setText(
                self._report_text
            )

    def accept(self):
        if not self._busy:
            super().accept()

    def reject(self):
        if not self._busy:
            super().reject()

    def closeEvent(self, event):
        if self._busy:
            event.ignore()
            return

        super().closeEvent(event)
