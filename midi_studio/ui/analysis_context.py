"""Minimal presentation of persistent musical analysis."""

from pathlib import Path
from dataclasses import dataclass

from PySide6.QtCore import QIODevice, QSaveFile, QStandardPaths, QThread, Signal
from PySide6.QtGui import QTextDocument, QTextCursor, QTextCharFormat
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QTabWidget,
    QTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from midi_studio.engine.lm_review import (
    ReviewError,
    generate_review,
)
from midi_studio.engine.briefing_review import review_preparation
from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine.theory_pipeline import (
    PIPELINE_VERSION, publish_theory, valid_musical_preparation,
)
from midi_studio.engine.report_products import (
    export_report_evidence, render_general_summary,
)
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


def load_analysis_context(path, database, *, include_products=False, include_evidence=False, force=False):
    """Read the current report; optionally derive both products from its snapshot."""

    store = EvidenceStore(database)

    analysis_id, reused = publish_theory(
        store, Path(path), **({"force": True} if force else {}),
        **({"include_briefing": True} if include_evidence else {})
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

    evidence = None
    if record.payload.get("presentation_version") != PRESENTATION_VERSION:
        evidence = recover_report_evidence(store.iter_records(analysis_id))
        text = render_theory_report(evidence)

    if not include_products:
        return text, reused

    try:
        if evidence is None:
            evidence = recover_report_evidence(store.iter_records(analysis_id))
    except Exception:
        return text, reused, None, None, "Structured evidence unavailable."

    warnings = []
    try:
        preparation = evidence.get("musical_preparation")
        summary = (preparation["summary"] if valid_musical_preparation(
            preparation, evidence.get("source", {}).get("midi_sha256"))
            else render_general_summary(evidence))
    except Exception:
        summary = None
        warnings.append("Summary unavailable.")
    try:
        structured = export_report_evidence(evidence, analysis_id, PIPELINE_VERSION)
    except Exception:
        structured = None
        warnings.append("JSON export unavailable.")
    products = (text, reused, summary, structured, " ".join(warnings))
    return (*products, evidence) if include_evidence else products


@dataclass(frozen=True)
class PreparedAnalysis:
    products: tuple
    evidence: dict


def prepare_analysis(path, database=None, *, force=False):
    """Prepare deterministic evidence only; never request an LM review."""
    if database is None:
        database = default_database()
    result = load_analysis_context(
        path, database, include_products=True, include_evidence=True,
        **({"force": True} if force else {}),
    )
    if len(result) != 6 or not isinstance(result[-1], dict):
        raise RuntimeError("Structured musical evidence unavailable")
    evidence = result[-1]
    if not valid_musical_preparation(evidence.get("musical_preparation"),
                                     evidence.get("source", {}).get("midi_sha256")):
        raise RuntimeError("Compatible musical preparation unavailable")
    return PreparedAnalysis(result[:5], evidence)


class _ContextWorker(QThread):
    """Background analysis and musical review operation."""

    products_ready = Signal()

    def __init__(self, path, database, parent=None, *, prepared=None, mode="review"):
        super().__init__(parent)

        self.path = Path(path)
        self.database = Path(database)
        self.prepared = prepared
        self.mode = mode
        self.refreshed = None

        self.result = None
        self.error = None
        self.review_text = None
        self.review_error = None
        self.summary_text = None
        self.json_text = None
        self.products_warning = ""

    def run(self):
        if self.mode == "inspection" and self.prepared is None:
            return

        try:
            if self.mode == "rerun":
                self.refreshed = prepare_analysis(self.path, self.database, force=True)
                self.prepared = self.refreshed
            elif self.mode != "review" and self.prepared is None:
                raise RuntimeError("Prepared analysis unavailable")
            if self.prepared is None:
                self.prepared = prepare_analysis(self.path, self.database)
            products = self.prepared.products
            if len(products) == 2:
                report, reused = products
            else:
                (report, reused, self.summary_text, self.json_text,
                 self.products_warning) = products
            self.result = report, reused

        except Exception as exc:
            self.error = (
                f"{type(exc).__name__}: {exc}"
            )
            return

        report, _ = self.result
        self.products_ready.emit()
        if self.mode != "review":
            return

        try:
            preparation = self.prepared.evidence.get("musical_preparation")
            if not valid_musical_preparation(
                preparation, self.prepared.evidence.get("source", {}).get("midi_sha256")
            ):
                self.review_error = "Compatible musical briefing unavailable."
                return
            review = review_preparation(preparation, provider=generate_review)
            if review.origin == "lm":
                self.review_text = review.text
            else:
                self.review_error = review.warning or "Review unavailable."
        except ReviewError as exc:
            self.review_error = str(exc)
        except Exception:
            self.review_error = "Unexpected review failure."


def load_midi_inspection(path):
    """Generate an independent deterministic MIDI report."""

    from midi_studio.midi.inspection.session import (
        MidiInspection,
    )
    from midi_studio.midi.inspection.report import (
        build_report,
    )
    from midi_studio.midi.inspection.markdown_report import (
        render_inspection_markdown,
    )

    inspection = MidiInspection.from_file(path)

    return render_inspection_markdown(
        build_report(inspection)
    )


class _InspectionWorker(QThread):
    """Independent, read-only inspection of the working MIDI."""

    def __init__(self, path, parent=None):
        super().__init__(parent)

        self.path = Path(path)
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = load_midi_inspection(
                self.path
            )
        except Exception as exc:
            self.error = (
                f"{type(exc).__name__}: {exc}"
            )


class _ReviewDocument(QTextDocument):
    """Never delegate document resource lookup to Qt or the widget."""

    def loadResource(self, resource_type, url):
        return None


def _render_review(widget, source):
    document = widget.document()
    features = QTextDocument.MarkdownFeature
    document.setMarkdown(
        source, features.MarkdownDialectGitHub | features.MarkdownNoHTML
    )
    # Remove active anchor metadata and replace image objects with inert text.
    edits = []
    block = document.begin()
    while block.isValid():
        iterator = block.begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            if fragment.isValid():
                fmt = fragment.charFormat()
                if fmt.isImageFormat() or fmt.isAnchor():
                    edits.append((fragment.position(), fragment.length(), fmt))
            iterator += 1
        block = block.next()
    cursor = QTextCursor(document)
    for position, length, fmt in reversed(edits):
        cursor.setPosition(position)
        cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
        if fmt.isImageFormat():
            cursor.insertText("[Image omitted]", QTextCharFormat())
        else:
            fmt.setAnchor(False)
            fmt.setAnchorHref("")
            fmt.setAnchorNames([])
            cursor.setCharFormat(fmt)
    widget.moveCursor(QTextCursor.MoveOperation.Start)


class AnalysisContextDialog(QDialog):

    def __init__(
        self,
        path,
        parent=None,
        *,
        database=None,
        prepared=None,
        mode="review",
    ):
        super().__init__(parent)

        self.path = Path(path)

        self.database = (
            Path(database)
            if database is not None
            else default_database()
        )

        self.setWindowTitle("Analysis")
        self.setModal(True)
        self.resize(840, 620)

        self.mode = mode
        self._busy = True
        self._report_text = None
        self._detail_text = None
        self._summary_text = None
        self._json_text = None

        self._inspection_text = None
        self._inspection_busy = False
        self._inspection_worker = None

        layout = QVBoxLayout(self)

        self.source_label = QLabel(self.path.name)
        layout.addWidget(self.source_label)

        self.status_label = QLabel(
            "Re-running deterministic analysis…" if mode == "rerun" else
            "Preparing musical review…" if mode == "review" else "Loading prepared report…"
        )

        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        layout.addWidget(self.progress)

        self.text = QTextEdit()
        self.text.setDocument(_ReviewDocument(self.text))
        self.text.setReadOnly(True)
        self.text.setPlaceholderText(
            "Analysis context will appear here."
        )

        self.tabs = QTabWidget()
        self.tabs.addTab(self.text, "Musical Review")
        self.summary_view = QTextEdit()
        self.summary_view.setReadOnly(True)
        self.summary_view.setPlaceholderText("Preparing musical summary...")
        self.tabs.addTab(self.summary_view, "Summary")
        self.detail_view = QTextEdit()
        self.detail_view.setReadOnly(True)
        self.detail_view.setPlaceholderText("Preparing detailed report...")
        self.tabs.addTab(self.detail_view, "Detailed Report")

        self.inspection_view = QTextEdit()
        self.inspection_view.setDocument(
            _ReviewDocument(self.inspection_view)
        )
        self.inspection_view.setReadOnly(True)
        self.inspection_view.setPlaceholderText(
            "MIDI inspection is generated on selection."
        )

        self.tabs.addTab(
            self.inspection_view, "MIDI Inspection"
        )

        layout.addWidget(self.tabs, 1)

        buttons = QHBoxLayout()
        self.export_btn = QPushButton("Export JSON")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self.export_json)
        buttons.addWidget(self.export_btn)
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
        self.tabs.currentChanged.connect(self._tab_changed)

        if mode != "review":
            if mode == "inspection":
                self.tabs.setCurrentWidget(self.inspection_view)
            else:
                self.tabs.setCurrentIndex(
                    2 if mode in ("detail", "rerun") else 1
                )
            self.text.setPlainText("Select Musical Review from the Analysis menu to request an LM review.")
        self.worker = _ContextWorker(
            self.path,
            self.database,
            self,
            prepared=prepared, mode=mode,
        )

        self.worker.products_ready.connect(self._analysis_ready)
        self.worker.finished.connect(
            self._analysis_finished
        )

        self.worker.start()

    def _analysis_ready(self):
        """Expose deterministic products while the LM request is running."""
        if self.worker.result is None:
            return
        if self._detail_text is not None:
            return
        self._detail_text = self.worker.result[0]
        self._summary_text = self.worker.summary_text
        self._json_text = self.worker.json_text
        if self._summary_text is not None:
            self.summary_view.setPlainText(self._summary_text)
        else:
            self.summary_view.setPlainText("Summary unavailable. See Detailed Report.")
        self.detail_view.setPlainText(self._detail_text)
        self.export_btn.setEnabled(self._json_text is not None)
        self._update_copy_state()
        if self._busy and self.mode == "review":
            self.status_label.setText(
                ("Analysis complete. Preparing musical review... "
                 + self.worker.products_warning).strip()
            )

    def _analysis_finished(self):
        self._busy = False

        self.progress.hide()
        self.close_btn.setEnabled(
            not self._inspection_busy
        )

        if self.worker.error is not None:
            self.status_label.setText(
                "Analysis failed."
            )

            self.text.setPlainText(
                self.worker.error
            )
            return

        if self.mode == "inspection" and self.worker.result is None:
            self.summary_view.setPlainText(
                "Prepared musical summary unavailable."
            )
            self.detail_view.setPlainText(
                "Prepared musical analysis unavailable."
            )
            if self._inspection_busy:
                self.status_label.setText(
                    "Preparing MIDI inspection…"
                )
            else:
                self.status_label.setText(
                    "MIDI inspection complete."
                    if self._inspection_text is not None
                    else "MIDI inspection unavailable."
                )
            self._update_copy_state()
            return

        self._analysis_ready()
        text, reused = self.worker.result
        if self.mode == "inspection":
            self.status_label.setText(
                "Preparing MIDI inspection…"
                if self._inspection_busy
                else (
                    "MIDI inspection complete."
                    if self._inspection_text is not None
                    else "MIDI inspection unavailable."
                )
            )
            self._update_copy_state()
            return

        if self.mode != "review":
            self.status_label.setText(("Deterministic analysis complete." if self.mode == "rerun" else
                                       "Prepared analysis.") + " " + self.worker.products_warning)
            self._update_copy_state()
            return

        if self.worker.review_text is not None:
            self._report_text = self.worker.review_text

            self.status_label.setText(
                "Musical review complete."
            )
        else:
            self._report_text = None

            reason = (
                self.worker.review_error
                or "Review unavailable."
            )

            self.status_label.setText(
                "Showing deterministic summary. "
                + reason
            )

        if self.worker.review_text is not None:
            try:
                _render_review(self.text, self._report_text)
            except Exception:
                self.text.setPlainText(self._report_text)
        else:
            self.text.setPlainText("Musical review unavailable. See Summary or Detailed Report.")
            if self.tabs.currentWidget() is not self.inspection_view:
                self.tabs.setCurrentIndex(
                    1 if self._summary_text is not None else 2
                )
            if self._summary_text is None:
                self.status_label.setText("Showing detailed analysis. " + reason)

        if self.worker.products_warning:
            self.status_label.setText(
                self.status_label.text() + " " + self.worker.products_warning
            )
        self._update_copy_state()

    def _tab_changed(self, *_):

        if self.tabs.currentWidget() is self.inspection_view:
            self._start_inspection()

        self._update_copy_state()

    def _start_inspection(self):

        # The report belongs to the current modal dialog
        # and its working MIDI document.
        if self._inspection_worker is not None:
            return

        self._inspection_busy = True
        self.close_btn.setEnabled(False)

        self.inspection_view.setPlainText(
            "Preparing MIDI inspection…"
        )

        self._inspection_worker = _InspectionWorker(
            self.path, self
        )

        self._inspection_worker.finished.connect(
            self._inspection_finished
        )

        self._inspection_worker.start()

    def _inspection_finished(self):

        worker = self._inspection_worker

        self._inspection_busy = False

        self.close_btn.setEnabled(
            not self._busy
        )

        if worker.error is not None:

            self._inspection_text = None

            self.inspection_view.setPlainText(
                "MIDI inspection unavailable.\n\n"
                + worker.error
            )

        elif worker.result is not None:

            self._inspection_text = worker.result

            try:
                _render_review(
                    self.inspection_view,
                    self._inspection_text,
                )
            except Exception:
                self.inspection_view.setPlainText(
                    self._inspection_text
                )

        if self.mode == "inspection":
            self.status_label.setText(
                "MIDI inspection complete."
                if self._inspection_text is not None
                else "MIDI inspection unavailable."
            )

        self._update_copy_state()

    def _active_text(self):

        return (
            self._report_text,
            self._summary_text,
            self._detail_text,
            self._inspection_text,
        )[self.tabs.currentIndex()]

    def _update_copy_state(self, *_):
        self.copy_btn.setEnabled(self._active_text() is not None)

    def copy_text(self):
        # Preserve the original source, including Markdown and final newline.
        text = self._active_text()
        if text is not None:
            QApplication.clipboard().setText(text)

    def export_json(self):
        if self._json_text is None:
            return
        dialog = QFileDialog(self, "Export analytical evidence")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter("JSON files (*.json)")
        dialog.setDefaultSuffix("json")
        dialog.selectFile(str(self.path.with_name(self.path.stem + "-analysis.json")))
        if not dialog.exec():
            return
        filename = dialog.selectedFiles()[0]
        if Path(filename).resolve() in (self.path.resolve(), self.database.resolve()):
            QMessageBox.warning(self, "Export JSON", "Cannot overwrite the MIDI source or evidence database.")
            return
        if not self._write_json(filename):
            QMessageBox.warning(self, "Export JSON", "Unable to save analytical evidence.")

    def _write_json(self, filename):
        """Write UTF-8 JSON atomically; leave existing files intact on failure."""
        payload = self._json_text.encode("utf-8")
        output = QSaveFile(str(filename))
        if not output.open(QIODevice.OpenModeFlag.WriteOnly):
            return False
        if output.write(payload) != len(payload):
            output.cancelWriting()
            return False
        return output.commit()

    def accept(self):
        if not self._busy and not self._inspection_busy:
            super().accept()

    def reject(self):
        if not self._busy and not self._inspection_busy:
            super().reject()

    def closeEvent(self, event):
        if self._busy or self._inspection_busy:
            event.ignore()
            return

        super().closeEvent(event)
