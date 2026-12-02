"""Compact control panel for parameterized post-FX settings."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from midi_studio.engine.post_fx import PostFxParams


def _spin(min_val: float, max_val: float, step: float, decimals: int, suffix: str = "") -> QDoubleSpinBox:
    sb = QDoubleSpinBox()
    sb.setRange(min_val, max_val)
    sb.setSingleStep(step)
    sb.setDecimals(decimals)
    if suffix:
        sb.setSuffix(suffix)
    return sb


class PostFxPanel(QWidget):
    """UI controls for PostFxParams with live change notifications."""

    params_changed = Signal(object)  # emits PostFxParams

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._block_signals = False

        self.enabled_chk = QCheckBox("Enable Post-FX")
        self.enabled_chk.setChecked(True)

        self.reset_btn = QPushButton("Reset")

        top_row = QHBoxLayout()
        top_row.addWidget(self.enabled_chk)
        top_row.addStretch()
        top_row.addWidget(self.reset_btn)

        self.gain_sb = _spin(-24.0, 18.0, 0.5, 1, " dB")
        self.low_db_sb = _spin(-18.0, 18.0, 0.5, 1, " dB")
        self.low_hz_sb = _spin(40.0, 400.0, 10.0, 0, " Hz")
        self.high_db_sb = _spin(-18.0, 18.0, 0.5, 1, " dB")
        self.high_hz_sb = _spin(2000.0, 14000.0, 250.0, 0, " Hz")
        self.comp_thresh_sb = _spin(-48.0, 0.0, 1.0, 1, " dB")
        self.comp_ratio_sb = _spin(1.0, 12.0, 0.25, 2, ":1")
        self.rev_mix_sb = _spin(0.0, 1.0, 0.05, 2)
        self.rev_decay_sb = _spin(0.2, 6.0, 0.1, 1, " s")

        form = QFormLayout()
        form.addRow("Output Gain:", self.gain_sb)
        form.addRow("Low Shelf Gain:", self.low_db_sb)
        form.addRow("Low Shelf Freq:", self.low_hz_sb)
        form.addRow("High Shelf Gain:", self.high_db_sb)
        form.addRow("High Shelf Freq:", self.high_hz_sb)
        form.addRow("Comp Threshold:", self.comp_thresh_sb)
        form.addRow("Comp Ratio:", self.comp_ratio_sb)
        form.addRow("Reverb Mix:", self.rev_mix_sb)
        form.addRow("Reverb Decay:", self.rev_decay_sb)

        lay = QVBoxLayout(self)
        lay.addLayout(top_row)
        lay.addLayout(form)
        lay.addStretch()

        self.set_params(PostFxParams())

        for w in (
            self.enabled_chk,
            self.gain_sb,
            self.low_db_sb,
            self.low_hz_sb,
            self.high_db_sb,
            self.high_hz_sb,
            self.comp_thresh_sb,
            self.comp_ratio_sb,
            self.rev_mix_sb,
            self.rev_decay_sb,
        ):
            if isinstance(w, QCheckBox):
                w.toggled.connect(self._emit_changed)
            else:
                w.valueChanged.connect(self._emit_changed)

        self.reset_btn.clicked.connect(lambda: self.set_params(PostFxParams()))

    def params(self) -> PostFxParams:
        return PostFxParams(
            enabled=self.enabled_chk.isChecked(),
            gain_db=self.gain_sb.value(),
            low_shelf_db=self.low_db_sb.value(),
            low_shelf_hz=self.low_hz_sb.value(),
            high_shelf_db=self.high_db_sb.value(),
            high_shelf_hz=self.high_hz_sb.value(),
            comp_threshold_db=self.comp_thresh_sb.value(),
            comp_ratio=self.comp_ratio_sb.value(),
            reverb_mix=self.rev_mix_sb.value(),
            reverb_decay_sec=self.rev_decay_sb.value(),
        )

    def set_params(self, p: PostFxParams) -> None:
        self._block_signals = True
        try:
            self.enabled_chk.setChecked(bool(p.enabled))
            self.gain_sb.setValue(float(p.gain_db))
            self.low_db_sb.setValue(float(p.low_shelf_db))
            self.low_hz_sb.setValue(float(p.low_shelf_hz))
            self.high_db_sb.setValue(float(p.high_shelf_db))
            self.high_hz_sb.setValue(float(p.high_shelf_hz))
            self.comp_thresh_sb.setValue(float(p.comp_threshold_db))
            self.comp_ratio_sb.setValue(float(p.comp_ratio))
            self.rev_mix_sb.setValue(float(p.reverb_mix))
            self.rev_decay_sb.setValue(float(p.reverb_decay_sec))
        finally:
            self._block_signals = False
        self._emit_changed()

    def _emit_changed(self, *_args) -> None:
        if not self._block_signals:
            self.params_changed.emit(self.params())