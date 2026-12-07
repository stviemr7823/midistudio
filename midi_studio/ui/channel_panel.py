"""16-channel mixer panel with Visibility (V), Mute (M), Solo (S), and patch status."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from midi_studio.engine.gm_spec import GM_FAMILIES, GM_INSTRUMENTS, midi_note_name
from midi_studio.models import ChannelSummary, MidiDocument


def _toggle_button(text: str, tooltip: str, checked: bool = False) -> QPushButton:
    btn = QPushButton(text)
    btn.setCheckable(True)
    btn.setChecked(checked)
    btn.setFixedSize(24, 22)
    btn.setToolTip(tooltip)
    return btn


class _ChannelRow(QFrame):
    toggled = Signal()
    patch_requested = Signal(int, int)
    soundfont_patch_requested = Signal(int)

    def __init__(self, channel: int) -> None:
        super().__init__()
        self.channel = channel

        self.vis_btn = _toggle_button("V", "Visible in 3D viewport", checked=True)
        self.mute_btn = _toggle_button("M", "Mute channel in live playback", checked=False)
        self.solo_btn = _toggle_button("S", "Solo channel in live playback & highlight in 3D", checked=False)

        self.vis_btn.setStyleSheet("QPushButton:checked { background-color: #2b5b84; color: white; }")
        self.mute_btn.setStyleSheet("QPushButton:checked { background-color: #8c3b3b; color: white; }")
        self.solo_btn.setStyleSheet("QPushButton:checked { background-color: #b58900; color: black; font-weight: bold; }")

        self.ch_lbl = QLabel(f"{channel + 1:02d}")
        self.ch_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ch_lbl.setMinimumWidth(
            self.ch_lbl.fontMetrics().horizontalAdvance("00") + 10
        )
        self.ch_lbl.setToolTip(f"MIDI channel {channel + 1}")

        self.name_lbl = QPushButton("—")
        self.name_lbl.setMinimumWidth(80)
        self._has_summary = False
        self._editing_enabled = False
        self.patch_menu = QMenu(self.name_lbl)
        for family, programs in GM_FAMILIES.items():
            submenu = self.patch_menu.addMenu(family)
            for program in programs:
                action = submenu.addAction(GM_INSTRUMENTS[program])
                action.setData(program)
                action.triggered.connect(
                    lambda _checked=False, p=program: self._request_patch(p)
                )
        self.patch_menu.addSeparator()
        self.assignment_action = self.patch_menu.addAction("Assign SoundFont Patch…")
        self.assignment_action.triggered.connect(self._request_assignment)
        self.name_lbl.setMenu(self.patch_menu)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 1, 4, 1)
        lay.setSpacing(4)

        lay.addWidget(self.ch_lbl)
        lay.addWidget(self.name_lbl, 1)
        lay.addWidget(self.vis_btn)
        lay.addWidget(self.mute_btn)
        lay.addWidget(self.solo_btn)

        self.vis_btn.toggled.connect(
            lambda _checked: self.toggled.emit()
        )
        self.mute_btn.toggled.connect(
            lambda _checked: self.toggled.emit()
        )
        self.solo_btn.toggled.connect(
            lambda _checked: self.toggled.emit()
        )

        self.set_summary(None)

    def _request_assignment(self, *_):
        if self._editing_enabled and self._has_summary:
            self.soundfont_patch_requested.emit(self.channel)

    def _request_patch(self, program: int) -> None:
        if self._editing_enabled and self._has_summary and self.channel != 9:
            self.patch_requested.emit(self.channel, program)

    def set_patch_editing_enabled(self, enabled: bool) -> None:
        self._editing_enabled = bool(enabled)
        editable = (
            self._editing_enabled
            and self._has_summary
        )

        for action in self.patch_menu.actions():
            if action.menu() is not None:
                action.setEnabled(self.channel != 9)
        if not editable:
            self.patch_menu.hide()

        self.name_lbl.setMenu(
            self.patch_menu if editable else None
        )
        self.name_lbl.setEnabled(self._has_summary)
        self.name_lbl.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            not editable,
        )
        self.name_lbl.setFocusPolicy(
            Qt.FocusPolicy.StrongFocus
            if editable else Qt.FocusPolicy.NoFocus
        )
        self.name_lbl.setDown(False)

    def set_summary(self, summary: Optional[ChannelSummary]) -> None:
        self._has_summary = summary is not None
        self.set_patch_editing_enabled(self._editing_enabled)
        if summary is None:
            self.name_lbl.setText("—")
            self.name_lbl.setStyleSheet("color: #666666;")
            self.name_lbl.setToolTip("No notes on this channel")
            self.setEnabled(False)
            return

        self.setEnabled(True)
        lo = midi_note_name(summary.pitch_min)
        hi = midi_note_name(summary.pitch_max)
        details = f"{lo}–{hi} | {summary.note_count:,} notes"

        if summary.patch_missing:
            self.name_lbl.setText(f"! {summary.gm_name}")
            self.name_lbl.setStyleSheet("color: #e67e22; font-weight: bold;")
            self.name_lbl.setToolTip(
                f"Patch missing in loaded SoundFonts: Bank {summary.bank}, Program {summary.program} "
                f"(GM: {summary.gm_name})\n{details}"
            )
        else:
            self.name_lbl.setText(summary.display_name)
            self.name_lbl.setStyleSheet("")
            self.name_lbl.setToolTip(
                f"{summary.display_name}\n"
                f"Bank {summary.bank}, Program {summary.program}\n"
                f"GM: {summary.gm_name} ({summary.family})\n"
                f"{details}"
            )


class ChannelPanel(QScrollArea):
    """Scrollable 16-channel mixer."""

    # Emits (visible_mask[16], muted_mask[16], solo_mask[16])
    mix_state_changed = Signal(list, list, list)
    patch_requested = Signal(int, int)
    soundfont_patch_requested = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.StyledPanel)

        container = QWidget()
        lay = QVBoxLayout(container)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(2)

        self._patch_labels = {}
        self._rows: list[_ChannelRow] = []
        for ch in range(16):
            row = _ChannelRow(ch)
            row.toggled.connect(self._emit_state)
            row.patch_requested.connect(self.patch_requested.emit)
            row.soundfont_patch_requested.connect(self.soundfont_patch_requested.emit)
            self._rows.append(row)
            lay.addWidget(row)
            row.hide()

        lay.addStretch()
        self.setWidget(container)

    def set_patch_editing_enabled(self, enabled: bool) -> None:
        for row in self._rows:
            row.set_patch_editing_enabled(enabled)

    def set_patch_labels(self, labels):
        self._patch_labels = dict(labels)

    def set_document(self, doc: Optional[MidiDocument]) -> None:
        for ch, row in enumerate(self._rows):
            summary = doc.channels.get(ch) if doc is not None else None
            row.set_summary(summary)
            if summary is not None and ch in self._patch_labels:
                name, detail = self._patch_labels[ch]
                row.name_lbl.setText(name)
                row.name_lbl.setStyleSheet("")
                row.name_lbl.setToolTip(detail)
            row.setVisible(summary is not None)
        self._emit_state()

    def reset_toggles(self) -> None:
        for row in self._rows:
            row.blockSignals(True)
            row.vis_btn.setChecked(True)
            row.mute_btn.setChecked(False)
            row.solo_btn.setChecked(False)
            row.blockSignals(False)
        self._emit_state()

    def mix_state(self) -> tuple[list[bool], list[bool], list[bool]]:
        vis = [r.vis_btn.isChecked() for r in self._rows]
        muted = [r.mute_btn.isChecked() for r in self._rows]
        solo = [r.solo_btn.isChecked() for r in self._rows]
        return vis, muted, solo

    def _emit_state(self) -> None:
        vis, muted, solo = self.mix_state()
        self.mix_state_changed.emit(vis, muted, solo)