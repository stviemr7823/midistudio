"""Score Overview header + Form & Brief tab (16-bar form table and symbolic brief)."""

from __future__ import annotations

from typing import Optional
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHeaderView,
    QLabel,
    QCheckBox,
    QTextEdit,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from midi_studio.engine.gm_spec import midi_note_name
from midi_studio.models import MidiDocument
from midi_studio.engine.midi_brief import metadata_observation_lines
from midi_studio.midi.metadata import read_metadata
from midi_studio.ui.brief_presentation import (
    concise_sections,
    key_description,
    meter_description,
    tempo_description,
)


def _format_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    mins, secs = divmod(total, 60)
    return f"{mins:02d}:{secs:02d}"


class ScoreOverviewWidget(QFrame):
    """Compact metadata card displayed above the 16-channel mixer."""

    def __init__(self) -> None:
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)

        self.title_lbl = QLabel("No MIDI loaded")
        self.title_lbl.setStyleSheet("font-weight: bold; font-size: 14px;")
        self.title_lbl.setWordWrap(True)
        lay.addWidget(self.title_lbl)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        self.key_val = QLabel("—")
        self.meter_val = QLabel("—")
        self.tempo_val = QLabel("—")
        self.bars_val = QLabel("—")
        self.dur_val = QLabel("—")
        self.density_val = QLabel("—")

        pairs = [
            ("Key:", self.key_val, 0, 0),
            ("Meter:", self.meter_val, 0, 2),
            ("Tempo:", self.tempo_val, 1, 0),
            ("Bars:", self.bars_val, 1, 2),
            ("Length:", self.dur_val, 2, 0),
            ("Density:", self.density_val, 2, 2),
        ]
        for label_text, val_lbl, r, c in pairs:
            lbl = QLabel(label_text)
            lbl.setStyleSheet("color: palette(midlight);")
            lbl.setAlignment(Qt.AlignmentFlag.AlignTop)
            val_lbl.setAlignment(Qt.AlignmentFlag.AlignTop)
            val_lbl.setWordWrap(True)
            grid.addWidget(lbl, r, c)
            grid.addWidget(val_lbl, r, c + 1)

        lay.addLayout(grid)

    def set_document(self, doc: Optional[MidiDocument]) -> None:
        if doc is None:
            self.title_lbl.setText("No MIDI loaded")
            for w in (self.key_val, self.meter_val, self.tempo_val, self.bars_val, self.dur_val, self.density_val):
                w.setText("—")
            return

        self.title_lbl.setText((getattr(doc, 'display_path', None) or doc.filepath).name)

        if doc.key_signatures:
            keys = list(dict.fromkeys(k.key for k in doc.key_signatures))
            self.key_val.setText(", ".join(keys[:3]) + ("…" if len(keys) > 3 else ""))
        else:
            self.key_val.setText("Unspecified")

        if doc.time_signatures:
            sigs = list(dict.fromkeys(t.signature for t in doc.time_signatures))
            self.meter_val.setText(", ".join(sigs))
        else:
            self.meter_val.setText("4/4")

        if doc.tempo_map:
            bpms = list(dict.fromkeys(t.bpm for t in doc.tempo_map))
            if len(bpms) == 1:
                self.tempo_val.setText(f"{bpms[0]:g} BPM")
            else:
                self.tempo_val.setText(f"{min(bpms):g}–{max(bpms):g} BPM")
        else:
            self.tempo_val.setText("120 BPM")

        self.bars_val.setText(str(doc.duration_bars))
        self.dur_val.setText(_format_duration(doc.duration_seconds))
        self.density_val.setText(f"{doc.note_density:.1f} n/bar")


def _overview_table(rows):
    """Present existing measurements without additional analysis."""
    parts = [
        '<table cellspacing="3" cellpadding="2">'
    ]

    for label, value in rows:
        parts.append(
            "<tr>"
            f"<td>{escape(str(label))}</td>"
            f"<td><b>{escape(str(value))}</b></td>"
            "</tr>"
        )

    parts.append("</table>")
    return "".join(parts)


def _measurement_html(doc):
    """Composition-wide measurements already supplied by the reader."""
    count = getattr(doc, "total_notes", None)
    dynamics = getattr(doc, "dynamic_range", {}) or {}
    activity = getattr(doc, "activity", None)

    rows = [
        ("Duration", _format_duration(doc.duration_seconds)),
        ("Measures", f"{doc.duration_bars:,}"),
        ("Tempo", tempo_description(doc)),
        ("Meter", meter_description(doc)),
        ("Key indications", key_description(doc)),
        ("Active channels", len(doc.channels)),
    ]

    if count is not None:
        rows.append(("Total notes", f"{count:,}"))

    if dynamics and count != 0:
        if "min" in dynamics and "max" in dynamics:
            rows.append((
                "Velocity range",
                f"{dynamics['min']:g}–{dynamics['max']:g}",
            ))

        if "avg" in dynamics:
            rows.append((
                "Mean velocity",
                f"{dynamics['avg']:g}",
            ))

    if activity is not None:
        rows.extend([
            ("Peak polyphony", activity.peak_polyphony),
            (
                "Mean active polyphony",
                f"{activity.mean_polyphony:.1f}",
            ),
        ])

    return _overview_table(rows)


def _instrumentation_html(doc):
    """Compact per-channel profile; preserve MIDI channel identity."""
    occupied = [
        (channel, summary)
        for channel, summary in sorted(doc.channels.items())
        if summary.note_count > 0
    ]

    if not occupied:
        return "<p>No sounding MIDI channels.</p>"

    parts = [
        '<table cellspacing="4" cellpadding="2">',
        "<tr>"
        "<th>Ch.</th>"
        "<th>Instrument</th>"
        "<th>Notes</th>"
        "<th>Pitch</th>"
        "<th>Velocity</th>"
        "<th>Peak poly.</th>"
        "</tr>",
    ]

    for channel, summary in occupied:
        low = getattr(summary, "velocity_min", 0)
        high = getattr(summary, "velocity_max", 0)

        velocity = (
            f"{low}–{high}" if high > 0 else "—"
        )

        activity = getattr(summary, "activity", None)

        polyphony = (
            str(activity.peak_polyphony)
            if activity is not None else "—"
        )

        pitch = (
            "—" if summary.is_percussion else
            f"{midi_note_name(summary.pitch_min)}"
            f"–{midi_note_name(summary.pitch_max)}"
        )

        values = (
            f"{channel + 1:02d}",
            summary.display_name,
            f"{summary.note_count:,}",
            pitch,
            velocity,
            polyphony,
        )

        parts.append(
            "<tr>"
            + "".join(
                f"<td>{escape(str(value))}</td>"
                for value in values
            )
            + "</tr>"
        )

    parts.append("</table>")
    return "".join(parts)


def _overview_html(doc):
    """Compose the musician-facing Overview from existing evidence."""
    parts = [f"<h2>{escape((getattr(doc, 'display_path', None) or doc.filepath).name)}</h2>"]
    midi = getattr(doc, "raw_midi", None)
    if midi is not None:
        metadata = read_metadata(midi)
        if metadata.title.strip():
            parts.append(f"<h3>{escape(metadata.title)}</h3>")
        if metadata.composer.strip():
            parts.append(f"<p><b>{escape(metadata.composer)}</b></p>")

    # Keep descriptive information near the filename, not below the long
    # instrumentation table. Retain the full metadata in Observations.
    parts.extend([
        "<h3>Observations</h3>",
        "<h4>Composition information (embedded MIDI metadata)</h4>",
    ])
    for entry in metadata_observation_lines(doc):
        parts.append("<p>" + escape(entry).replace("\n", "<br>") + "</p>")

    parts.extend([
        "<h3>Overview</h3>",
        _measurement_html(doc),
        "<h3>Instrumentation</h3>",
        _instrumentation_html(doc),
    ])
    for heading, content in concise_sections(doc):
        if heading in ("Overview", "Instrumentation"):
            continue
        body = escape(content).replace("\n", "<br>")
        parts.append(f"<h3>{escape(heading)}</h3><p>{body}</p>")

    if getattr(doc, "prepared_analysis", None) is not None:
        parts.append(
            "<p><i>Deterministic analysis available.</i></p>"
        )

    return "".join(parts)


class AnalysisPanel(QWidget):
    """Form & Brief tab: 16-bar form table alongside the symbolic musical brief."""

    def __init__(self) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        self.form_table = QTableWidget(0, 4)
        self.form_table.setHorizontalHeaderLabels(["Measures", "Notes", "Avg. Velocity", "Pitch Range"])
        self.form_table.verticalHeader().setVisible(False)
        self.form_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.form_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.form_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        self._brief_document = None

        self.technical_chk = QCheckBox("Technical Details")
        self.technical_chk.setToolTip(
            "Show the complete original analytical brief"
        )
        self.technical_chk.toggled.connect(self._refresh_brief)

        self.brief_view = QTextEdit()
        self.brief_view.setReadOnly(True)
        self.brief_view.setPlaceholderText(
            "Open a MIDI file to view its musical brief."
        )
        self.brief_view.document().setDocumentMargin(10)

        brief_container = QWidget()
        brief_layout = QVBoxLayout(brief_container)
        brief_layout.setContentsMargins(0, 0, 0, 0)
        brief_layout.setSpacing(4)
        brief_layout.addWidget(self.technical_chk)
        brief_layout.addWidget(self.brief_view, 1)

        splitter.addWidget(self.form_table)
        splitter.addWidget(brief_container)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)

        lay.addWidget(splitter)

    def set_document(self, doc: Optional[MidiDocument]) -> None:
        self._brief_document = doc
        self.form_table.setRowCount(0)
        if doc is None:
            self._refresh_brief()
            return

        self.form_table.setRowCount(len(doc.sections))
        for row, sec in enumerate(doc.sections):
            pitch_range = f"{midi_note_name(sec.pitch_min)}–{midi_note_name(sec.pitch_max)}"
            items = [
                QTableWidgetItem(sec.bars),
                QTableWidgetItem(str(sec.total_notes)),
                QTableWidgetItem(f"{sec.avg_velocity:.1f}"),
                QTableWidgetItem(pitch_range),
            ]
            for col, item in enumerate(items):
                if col in (1, 2):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.form_table.setItem(row, col, item)

        self._refresh_brief()

    def _refresh_brief(self, _checked=False):
        doc = self._brief_document
        self.technical_chk.setEnabled(doc is not None)

        if doc is None:
            self.brief_view.clear()
            return

        if self.technical_chk.isChecked():
            mono = QFont("Monospace")
            mono.setStyleHint(QFont.StyleHint.TypeWriter)
            self.brief_view.setFont(mono)
            self.brief_view.document().setDefaultFont(mono)
            self.brief_view.setPlainText(doc.brief_text)
            return

        font = self.font()
        self.brief_view.setFont(font)
        self.brief_view.document().setDefaultFont(font)

        self.brief_view.setHtml(_overview_html(doc))
