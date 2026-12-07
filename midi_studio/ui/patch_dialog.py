"""Minimal channel-specific SoundFont assignment dialog."""

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)

from midi_studio.audio.patch_assignments import (
    PatchAssignment,
    canonical_path,
)
from midi_studio.audio.sf_inspect import inspect_bank


class PatchDialog(QDialog):

    def __init__(
        self,
        channel,
        soundfonts,
        current=None,
        parent=None,
    ):
        super().__init__(parent)

        self.channel = channel
        self._presets = []
        self._cache = {}

        self.setWindowTitle(
            f"Assign Patch — Channel {channel + 1}"
        )
        self.setMinimumWidth(380)

        self.soundfont = QComboBox()
        self.bank = QComboBox()
        self.instrument = QComboBox()

        self.status = QLabel()
        self.status.setWordWrap(True)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        self.ok_button = self.buttons.button(
            QDialogButtonBox.StandardButton.Ok
        )

        form = QFormLayout()
        form.addRow("SoundFont", self.soundfont)
        form.addRow("Bank", self.bank)
        form.addRow("Instrument", self.instrument)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.status)
        layout.addWidget(self.buttons)

        self.soundfont.addItem(
            "Default SoundFont (follow MIDI)", None
        )

        paths = tuple(dict.fromkeys(
            canonical_path(p)
            for p in soundfonts
            if Path(p).suffix.lower() in (".sf2", ".sf3")
        ))

        for path in paths:
            name = Path(path).name

            if sum(
                Path(p).name == name for p in paths
            ) > 1:
                name = path

            self.soundfont.addItem(name, path)

        self.soundfont.currentIndexChanged.connect(
            self._soundfont_changed
        )
        self.bank.currentIndexChanged.connect(
            self._bank_changed
        )
        self.instrument.currentIndexChanged.connect(
            self._update_acceptance
        )

        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        self._soundfont_changed()

        if current is not None:
            index = self.soundfont.findData(
                current.soundfont
            )

            if index < 0:
                self.soundfont.addItem(
                    f"{Path(current.soundfont).name} "
                    "(not registered)",
                    current.soundfont,
                )
                index = self.soundfont.count() - 1

                self._cache[current.soundfont] = (
                    [],
                    "SoundFont is no longer registered.",
                )

            self.soundfont.setCurrentIndex(index)

            bank_index = self.bank.findData(current.bank)

            if bank_index >= 0:
                self.bank.setCurrentIndex(bank_index)

                preset_index = self.instrument.findData(
                    current.program
                )

                self.instrument.setCurrentIndex(
                    preset_index
                )
            else:
                self.bank.setCurrentIndex(-1)

            self._update_acceptance()

    def _soundfont_changed(self, *_):
        path = self.soundfont.currentData()

        self.bank.blockSignals(True)
        self.instrument.blockSignals(True)

        try:
            self.bank.clear()
            self.instrument.clear()
            self._presets = []

            if path is None:
                self.status.setText("")
                self.bank.setEnabled(False)
                self.instrument.setEnabled(False)
            else:
                if path not in self._cache:
                    try:
                        if not Path(path).is_file():
                            raise ValueError(
                                "SoundFont file is missing."
                            )

                        presets = inspect_bank(path)

                        presets = [
                            p for p in presets
                            if 0 <= p.bank <= 16383
                            and 0 <= p.program <= 127
                        ]

                        self._cache[path] = (
                            presets,
                            "" if presets else
                            "No usable presets found.",
                        )

                    except Exception as exc:
                        self._cache[path] = (
                            [], str(exc)
                        )

                self._presets, error = self._cache[path]
                self.status.setText(error)

                for bank in sorted({
                    p.bank for p in self._presets
                }):
                    self.bank.addItem(
                        f"{bank:03d}", bank
                    )

                self.bank.setEnabled(
                    bool(self._presets)
                )

        finally:
            self.bank.blockSignals(False)
            self.instrument.blockSignals(False)

        self._bank_changed()

    def _bank_changed(self, *_):
        bank = self.bank.currentData()

        self.instrument.blockSignals(True)

        try:
            self.instrument.clear()

            presets = {
                p.program: p
                for p in self._presets
                if p.bank == bank
            }

            for program, preset in sorted(
                presets.items()
            ):
                self.instrument.addItem(
                    f"{program:03d} — {preset.name}",
                    program,
                )

            self.instrument.setEnabled(
                bool(presets)
            )

        finally:
            self.instrument.blockSignals(False)

        self._update_acceptance()

    def _update_acceptance(self, *_):
        default = self.soundfont.currentData() is None

        valid = (
            self.bank.currentIndex() >= 0
            and self.instrument.currentIndex() >= 0
        )

        self.ok_button.setEnabled(
            default or valid
        )

    def accept(self):
        if self.ok_button.isEnabled():
            super().accept()

    def assignment(self):
        """None means follow the original MIDI."""
        path = self.soundfont.currentData()

        if path is None:
            return None

        if not self.ok_button.isEnabled():
            raise ValueError(
                "No valid instrument selected."
            )

        return PatchAssignment(
            self.channel,
            path,
            self.bank.currentData(),
            self.instrument.currentData(),
        )
