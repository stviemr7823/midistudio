"""Reusable UI widgets: spin boxes, PresetBar, and FileList."""

from __future__ import annotations

import json
from typing import Sequence

from PySide6.QtCore import QSettings, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

# Effect presets: name -> values matching the spin-box order they drive.
# Reverb: (room_size, damping, width, level)
REVERB_PRESETS: dict[str, tuple[float, float, float, float]] = {
    "FluidSynth default": (0.2, 0.0, 0.5, 0.9),
    "Dry": (0.1, 0.5, 0.5, 0.15),
    "Small room": (0.3, 0.4, 0.6, 0.5),
    "Large room": (0.55, 0.3, 0.8, 0.7),
    "Concert hall": (0.8, 0.2, 0.9, 0.8),
    "Cathedral": (1.1, 0.1, 1.0, 1.0),
}

from midi_studio.audio.acoustic_presets import ACOUSTIC_PRESETS

REVERB_PRESETS.update(ACOUSTIC_PRESETS)

# Chorus: (voices, level, speed_hz, depth_ms)
CHORUS_PRESETS: dict[str, tuple[int, float, float, float]] = {
    "FluidSynth default": (3, 2.0, 0.3, 8.0),
    "Subtle": (2, 0.8, 0.2, 4.0),
    "Slow shimmer": (3, 2.0, 0.15, 10.0),
    "Lush": (4, 3.0, 0.4, 12.0),
    "Wide ensemble": (5, 2.5, 0.6, 15.0),
}


def spin(lo: float, hi: float, val: float, step: float = 0.1, decimals: int = 2) -> QDoubleSpinBox:
    w = QDoubleSpinBox()
    w.setRange(lo, hi)
    w.setSingleStep(step)
    w.setDecimals(decimals)
    w.setValue(val)
    return w


def ispin(lo: int, hi: int, val: int) -> QSpinBox:
    w = QSpinBox()
    w.setRange(lo, hi)
    w.setValue(val)
    return w


class PresetBar(QWidget):
    """Combo box + Save/Delete for a group of numeric widgets."""

    preset_applied = Signal()

    def __init__(
        self,
        key: str,
        builtins: dict[str, Sequence[float]],
        widgets: list[QSpinBox | QDoubleSpinBox],
        settings: QSettings,
    ) -> None:
        super().__init__()
        self.key = key
        self.builtins = builtins
        self.widgets = widgets
        self.settings = settings
        self._applying = False

        self.combo = QComboBox()
        save_btn = QPushButton("Save as...")
        delete_btn = QPushButton("Delete")
        self.combo.activated.connect(self.apply)
        save_btn.clicked.connect(self.save)
        delete_btn.clicked.connect(self.delete)

        for w in self.widgets:
            w.valueChanged.connect(self._on_widget_edited)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel("Preset:"))
        row.addWidget(self.combo, 1)
        row.addWidget(save_btn)
        row.addWidget(delete_btn)
        self.refresh()

    def _on_widget_edited(self) -> None:
        if self._applying or self.combo.currentIndex() == 0:
            return
        values = self.lookup(self.combo.currentText())
        if values is None:
            self.combo.setCurrentIndex(0)
            self.remember()
            return
        current = [w.value() for w in self.widgets]
        if not all(abs(c - float(v)) < 1e-6 for c, v in zip(current, values)):
            self.combo.setCurrentIndex(0)
            self.remember()

    def user_presets(self) -> dict[str, list[float]]:
        try:
            return json.loads(str(self.settings.value(f"presets_{self.key}", "{}")))
        except ValueError:
            return {}

    def refresh(self, select: str | None = None) -> None:
        self.combo.clear()
        self.combo.addItem("(custom)")
        self.combo.addItems(list(self.builtins))
        self.combo.addItems([f"* {name}" for name in self.user_presets()])
        if select:
            self.combo.setCurrentText(select)

    def lookup(self, label: str) -> Sequence[float] | None:
        if label.startswith("* "):
            return self.user_presets().get(label[2:])
        return self.builtins.get(label)

    def apply(self) -> None:
        values = self.lookup(self.combo.currentText())
        if values:
            self._applying = True
            try:
                for w, v in zip(self.widgets, values):
                    w.setValue(int(v) if isinstance(w, QSpinBox) else float(v))
            finally:
                self._applying = False
            self.preset_applied.emit()
        self.remember()

    def save(self) -> None:
        name, ok = QInputDialog.getText(self, "Save preset", "Preset name:")
        name = name.strip()
        if not ok or not name:
            return
        presets = self.user_presets()
        presets[name] = [w.value() for w in self.widgets]
        self.settings.setValue(f"presets_{self.key}", json.dumps(presets))
        self.refresh(select=f"* {name}")
        self.remember()

    def delete(self) -> None:
        label = self.combo.currentText()
        if not label.startswith("* "):
            QMessageBox.information(self, "MIDI Studio", "Only your own presets can be deleted.")
            return
        presets = self.user_presets()
        presets.pop(label[2:], None)
        self.settings.setValue(f"presets_{self.key}", json.dumps(presets))
        self.refresh()
        self.remember()

    def _sel_key(self) -> str:
        return f"preset_sel_{self.key}"

    def remember(self) -> None:
        self.settings.setValue(self._sel_key(), self.combo.currentText())

    def restore(self) -> None:
        label = str(self.settings.value(self._sel_key(), "(custom)"))
        values = self.lookup(label)
        if values is None:
            return
        current = [w.value() for w in self.widgets]
        if all(abs(c - float(v)) < 1e-6 for c, v in zip(current, values)):
            self.combo.setCurrentText(label)


class FileList(QGroupBox):
    """A list of file paths with Add / Remove / optional Up / Down buttons."""

    items_changed = Signal()

    def __init__(self, title: str, file_filter: str, reorder: bool = False) -> None:
        super().__init__(title)
        self.file_filter = file_filter
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)

        add_btn = QPushButton("Add...")
        rem_btn = QPushButton("Remove")
        add_btn.clicked.connect(self.add_via_dialog)
        rem_btn.clicked.connect(self.remove)

        row = QHBoxLayout()
        row.addWidget(add_btn)
        row.addWidget(rem_btn)
        if reorder:
            up_btn = QPushButton("Up")
            down_btn = QPushButton("Down")
            up_btn.clicked.connect(lambda: self.move(-1))
            down_btn.clicked.connect(lambda: self.move(1))
            row.addWidget(up_btn)
            row.addWidget(down_btn)
        row.addStretch()

        lay = QVBoxLayout(self)
        lay.addWidget(self.list)
        lay.addLayout(row)

    def add_via_dialog(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Select files", "", self.file_filter)
        self.add_paths(files)

    def add_paths(self, paths: Sequence[str], dedupe: bool = False) -> None:
        existing = set(self.items()) if dedupe else set()
        added = False
        for path in paths:
            if dedupe and path in existing:
                continue
            self.list.addItem(path)
            existing.add(path)
            added = True
        if added:
            self.items_changed.emit()

    def remove(self) -> None:
        selected = self.list.selectedItems()
        if not selected:
            return
        for item in selected:
            self.list.takeItem(self.list.row(item))
        self.items_changed.emit()

    def move(self, delta: int) -> None:
        row = self.list.currentRow()
        if row < 0 or not 0 <= row + delta < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(row + delta, item)
        self.list.setCurrentRow(row + delta)
        self.items_changed.emit()

    def items(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]

    def set_items(self, items: Sequence[str]) -> None:
        self.list.clear()
        self.list.addItems(list(items))
        self.items_changed.emit()