"""Hierarchical presentation of symbolic and acoustic findings."""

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
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from midi_studio.engine.diagnostics import Diagnostic

_SEVERITY_COLORS: dict[str, QColor] = {
    "error": QColor("#e74c3c"),
    "warning": QColor("#e67e22"),
    "info": QColor("#5dade2"),
}


_RULE_LABELS = {
    "hard_range": "Instrument range",
    "extreme_tessitura": "Extreme tessitura",
    "monophonic_overlap": "Overlapping notes",
    "breath_limit": "Breath limitations",
    "string_chord": "String chords",
    "bowed_double_stop": "Double stops",
    "low_interval_mud": "Low-register intervals",
    "silent_render": "Silent audio render",
    "sample_clipping": "Audio clipping",
    "near_clip_peak": "Near-clipping peaks",
    "low_end_buildup": "Low-frequency buildup",
}

_SEVERITY_LABELS = {
    "error": "Errors",
    "warning": "Warnings",
    "info": "Information",
}


class ProblemsPanel(QWidget):
    """Filterable findings tree with click-to-seek support."""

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

        # Severity -> category -> individual finding.
        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(
            ["Finding", "Channel", "Bars", "Time"]
        )
        self.tree.setEditTriggers(
            QTreeWidget.EditTrigger.NoEditTriggers
        )
        self.tree.setSelectionBehavior(
            QTreeWidget.SelectionBehavior.SelectRows
        )
        self.tree.setSelectionMode(
            QTreeWidget.SelectionMode.SingleSelection
        )
        self.tree.setUniformRowHeights(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setAlternatingRowColors(True)

        header = self.tree.header()
        header.setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        for column in (1, 2, 3):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        header.setStretchLastSection(False)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addLayout(filter_bar)
        lay.addWidget(self.tree, 1)

        self.err_chk.toggled.connect(self._apply_filters)
        self.warn_chk.toggled.connect(self._apply_filters)
        self.info_chk.toggled.connect(self._apply_filters)
        self.channel_combo.currentIndexChanged.connect(self._apply_filters)
        self.tree.itemClicked.connect(self._on_item_clicked)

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

        self.tree.setUpdatesEnabled(False)
        try:
            self.tree.clear()

            for severity, label in _SEVERITY_LABELS.items():
                findings = [
                    d for d in self._visible_items
                    if d.severity == severity
                ]
                if not findings:
                    continue

                root = QTreeWidgetItem(
                    [f"{label} ({len(findings)})"]
                )
                root.setForeground(
                    0, _SEVERITY_COLORS[severity]
                )

                font = root.font(0)
                font.setBold(True)
                root.setFont(0, font)

                self.tree.addTopLevelItem(root)

                categories = {}
                for d in findings:
                    categories.setdefault(d.rule_id, []).append(d)

                def category_label(rule):
                    return _RULE_LABELS.get(
                        rule, rule.replace("_", " ").capitalize()
                    )

                for rule in sorted(
                    categories, key=lambda r: (category_label(r), r)
                ):
                    items = categories[rule]
                    branch = QTreeWidgetItem([
                        f"{category_label(rule)} ({len(items)})"
                    ])
                    branch.setToolTip(0, rule)
                    root.addChild(branch)

                    for d in sorted(
                        items,
                        key=lambda item: (
                            item.time_sec,
                            item.bar_start,
                            item.channel,
                            item.bar_end,
                            item.summary,
                        ),
                    ):
                        channel = (
                            "Global" if d.channel < 0
                            else f"Ch {d.channel + 1}"
                        )
                        bars = (
                            str(d.bar_start)
                            if d.bar_start == d.bar_end
                            else f"{d.bar_start}–{d.bar_end}"
                        )

                        mins, secs = divmod(int(d.time_sec), 60)

                        leaf = QTreeWidgetItem([
                            d.summary,
                            channel,
                            bars,
                            f"{mins:02d}:{secs:02d}",
                        ])

                        # Preserve the original diagnostic object,
                        # including its tier and exact seek position.
                        leaf.setData(
                            0, Qt.ItemDataRole.UserRole, d
                        )
                        leaf.setToolTip(
                            0, f"[{d.rule_id}] ({d.tier})\\n{d.summary}"
                        )
                        branch.addChild(leaf)

                    branch.setExpanded(False)

                root.setExpanded(severity == "error")

        finally:
            self.tree.setUpdatesEnabled(True)

        self.summary_lbl.setText(
            f"Showing {len(self._visible_items)} "
            f"of {len(self._all_items)} findings"
        )

    def _on_item_clicked(
        self, item: QTreeWidgetItem, _column: int
    ) -> None:
        diagnostic = item.data(0, Qt.ItemDataRole.UserRole)

        if isinstance(diagnostic, Diagnostic):
            self.diagnostic_selected.emit(diagnostic)
