"""Explicit initial MIDI effect settings, distinct from synth-wide effects."""
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QSpinBox, QVBoxLayout)


class InitialEffectsDialog(QDialog):
    def __init__(self, channel, initial, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Initial MIDI effects — Channel {channel + 1}")
        self.initial = initial
        layout = QVBoxLayout(self)
        explanation = QLabel("Set MIDI effect sends at the beginning of the sequence. "
                             "Later changes are preserved. These are not global synthesizer effects.")
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        form = QFormLayout()
        layout.addLayout(form)
        self.reverb = self._spin(initial.reverb)
        self.chorus = self._spin(initial.chorus)
        form.addRow("Reverb (CC91)", self.reverb)
        form.addRow("Chorus (CC93)", self.chorus)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                   QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _spin(self, value):
        spin = QSpinBox(self)
        spin.setRange(-1 if value is None else 0, 127)
        if value is None:
            spin.setSpecialValueText("Unspecified")
        spin.setValue(-1 if value is None else value)
        return spin

    def changes(self):
        result = {}
        for name in ("reverb", "chorus"):
            value = getattr(self, name).value()
            if value >= 0 and value != getattr(self.initial, name):
                result[name] = value
        return result
