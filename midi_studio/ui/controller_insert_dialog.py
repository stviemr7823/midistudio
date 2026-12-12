"""Consolidated controller insertion dialog; no document mutation."""
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout,
                               QComboBox, QSpinBox, QLabel)
from midi_studio.midi.inspection.controller_position import locate, positions


class ControllerInsertDialog(QDialog):
    def __init__(self, parent, event_map, ppqn, channel, tick, controllers):
        super().__init__(parent)
        self.setWindowTitle("Insert MIDI Controller")
        self.setMinimumWidth(340)
        self.measures = event_map.measures
        self.ppqn = ppqn
        index, beat, offset = locate(self.measures, ppqn, tick)
        form = QFormLayout(self)
        form.addRow("Channel:", QLabel(str(channel + 1)))
        self.controller = QComboBox()
        for cc, name in controllers.items():
            self.controller.addItem(f"{name} (CC{cc})", cc)
        form.addRow("Controller:", self.controller)
        self.measure = QSpinBox()
        self.measure.setRange(1, len(self.measures))
        self.measure.setValue(index + 1)
        form.addRow("Measure:", self.measure)
        self.beat = QComboBox()
        form.addRow("Beat (denominator note):", self.beat)
        self.offset = QSpinBox()
        form.addRow("Ticks into beat:", self.offset)
        self.value = QSpinBox()
        self.value.setRange(0, 127)
        form.addRow("Value:", self.value)
        self.preview = QLabel()
        form.addRow("Exact MIDI tick:", self.preview)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        self.measure.valueChanged.connect(self._measure_changed)
        self.beat.currentIndexChanged.connect(self._beat_changed)
        self.offset.valueChanged.connect(self._preview)
        self._measure_changed()
        self.beat.setCurrentIndex(self.beat.findData(beat))
        self.offset.setValue(offset)
        self._preview()

    def _measure_changed(self, *_):
        index = self.measure.value() - 1
        self.bounds = positions(self.measures[index], self.ppqn,
                                terminal=index == len(self.measures)-1)
        self.beat.blockSignals(True)
        self.beat.clear()
        for beat in self.bounds:
            self.beat.addItem(str(beat), beat)
        self.beat.blockSignals(False)
        self._beat_changed()

    def _beat_changed(self, *_):
        bounds = self.bounds.get(self.beat.currentData())
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bounds is not None)
        self.offset.setRange(0, bounds[1]-bounds[0] if bounds else 0)
        self.offset.setValue(0)
        self._preview()

    def _preview(self, *_):
        bounds = self.bounds.get(self.beat.currentData())
        self.preview.setText(str(bounds[0] + self.offset.value()) if bounds else "Unavailable")

    def selection(self):
        lo, _ = self.bounds[self.beat.currentData()]
        return self.controller.currentData(), lo + self.offset.value(), self.value.value()


def request_controller_insert(parent, event_map, ppqn, channel, tick, controllers):
    dialog = ControllerInsertDialog(parent, event_map, ppqn, channel, tick, controllers)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return dialog.selection()
    return None
