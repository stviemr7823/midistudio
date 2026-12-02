"""IDE-style filterable Problems panel for Tier 1 (symbolic) and Tier 2 (acoustic) diagnostics."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from midi_studio.engine.diagnostics import Diagnostic

_SEVERITY_COLORS: dict[str, QColor] = {
    "error": QColor("#e74c3c"),
    "warning": QColor("#e67e22"),
    "info": QColor("#5dade2"),
}


class ProblemsPanel(QWidget):
    """Filterable diagnostics table with click-to-seek support."""

    diagnostic_selected = Signal(object)  # emits Diagnostic

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._all_items: list[Diagnostic] = []
        self._visible_items: list[Diagnostic] = []

        # Filter bar
        filter_bar = QHBoxLayout()
        filter_bar.setContentsMargins(0, 0, 0, 0)

        self.err_chk = QCheckBox("Errors (0)")
        self.err_chk.setChecked(True)
        self.warn_chk = QCheckBox("Warnings (0)")
        self.warn_chk.setChecked(True)
        self.info_chk = QCheckBox("Info (0)")
        self.info_chk.setChecked(True)

        self.channel_combo = QComboBox()
        self.channel_combo.addItem("All Channels", None)
        self.channel_combo.addItem("Global", -1)
        for ch in range(16):
            self.channel_combo.addItem(f"Ch {ch + 1}", ch)

        self.summary_lbl = QLabel("No diagnostics")
        self.summary_lbl.setStyleSheet("color: #888888;")

        filter_bar.addWidget(self.err_chk)
        filter_bar.addWidget(self.warn_chk)
        filter_bar.addWidget(self.info_chk)
        filter_bar.addSpacing(12)
        filter_bar.addWidget(QLabel("Channel:"))
        filter_bar.addWidget(self.channel_combo)
        filter_bar.addStretch()
        filter_bar.addWidget(self.summary_lbl)

        # Table
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Severity", "Channel", "Bars", "Time", "Finding"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addLayout(filter_bar)
        lay.addWidget(self.table, 1)

        self.err_chk.toggled.connect(self._apply_filters)
        self.warn_chk.toggled.connect(self._apply_filters)
        self.info_chk.toggled.connect(self._apply_filters)
        self.channel_combo.currentIndexChanged.connect(self._apply_filters)
        self.table.cellClicked.connect(self._on_row_clicked)

    def set_diagnostics(self, items: list[Diagnostic]) -> None:
        self._all_items = list(items)
        err_n = sum(1 for d in self._all_items if d.severity == "error")
        warn_n = sum(1 for d in self._all_items if d.severity == "warning")
        info_n = sum(1 for d in self._all_items if d.severity == "info")

        self.err_chk.setText(f"Errors ({err_n})")
        self.warn_chk.setText(f"Warnings ({warn_n})")
        self.info_chk.setText(f"Info ({info_n})")
        self._apply_filters()

    def _apply_filters(self) -> None:
        allowed_sev: set[str] = set()
        if self.err_chk.isChecked():
            allowed_sev.add("error")
        if self.warn_chk.isChecked():
            allowed_sev.add("warning")
        if self.info_chk.isChecked():
            allowed_sev.add("info")

        ch_filter = self.channel_combo.currentData()
        self._visible_items = [
            d
            for d in self._all_items
            if d.severity in allowed_sev and (ch_filter is None or d.channel == ch_filter)
        ]

        self.table.setRowCount(len(self._visible_items))
        for row, d in enumerate(self._visible_items):
            sev_item = QTableWidgetItem(d.severity.upper())
            sev_color = _SEVERITY_COLORS.get(d.severity)
            if sev_color is not None:
                sev_item.setForeground(sev_color)

            ch_text = "Global" if d.channel < 0 else f"Ch {d.channel + 1}"
            bars_text = f"{d.bar_start}" if d.bar_start == d.bar_end else f"{d.bar_start}–{d.bar_end}"
            mins, secs = divmod(int(d.time_sec), 60)
            time_text = f"{mins:02d}:{secs:02d}"

            ch_item = QTableWidgetItem(ch_text)
            bars_item = QTableWidgetItem(bars_text)
            time_item = QTableWidgetItem(time_text)
            msg_item = QTableWidgetItem(f"[{d.rule_id}] {d.summary}")
            msg_item.setToolTip(d.summary)

            bars_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            time_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            self.table.setItem(row, 0, sev_item)
            self.table.setItem(row, 1, ch_item)
            self.table.setItem(row, 2, bars_item)
            self.table.setItem(row, 3, time_item)
            self.table.setItem(row, 4, msg_item)

        self.summary_lbl.setText(
            f"Showing {len(self._visible_items)} of {len(self._all_items)} diagnostic(s)"
        )

    def _on_row_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._visible_items):
            self.diagnostic_selected.emit(self._visible_items[row])