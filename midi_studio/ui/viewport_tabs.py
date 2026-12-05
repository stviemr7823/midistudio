"""Independent musical views sharing document and playback state."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from midi_studio.ui.viewport_3d import SequenceViewport3D
from midi_studio.ui.viewport_pitch import PitchViewport
from midi_studio.ui.viewport_melodic import MelodicViewport


class TabbedViewport3D(QWidget):
    """Host independent visualizations without modifying the 3D renderer."""

    view_mode_changed = Signal(str)

    def __init__(
        self,
        viewport: SequenceViewport3D,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.viewport = viewport
        self.tab_bar = QTabBar(self)
        self.tab_bar.setExpanding(False)
        self.tab_bar.setDrawBase(False)

        self.stack = QStackedWidget(self)
        self._views = []
        self._camera_control = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.header_layout = QHBoxLayout()
        self.header_layout.setContentsMargins(0, 0, 0, 0)
        self.header_layout.setSpacing(6)
        self.header_layout.addWidget(self.tab_bar)
        self.header_layout.addStretch(1)

        layout.addLayout(self.header_layout)
        layout.addWidget(self.stack, 1)

        self._add_view(
            "velocity_bars", "Velocity", self.viewport
        )
        self._add_view(
            "pitch_contour", "Pitch",
            PitchViewport()
        )
        melodic_view = MelodicViewport()
        self.stack.addWidget(melodic_view)
        self._views.append(melodic_view)

        self.pitch_mode_combo = QComboBox(self)
        self.pitch_mode_combo.addItem(
            "Pitch", "pitch_contour"
        )
        self.pitch_mode_combo.addItem(
            "Melodic Runs", "melodic_runs"
        )
        self.pitch_mode_combo.setToolTip(
            "Pitch visualization mode"
        )
        self.header_layout.addWidget(self.pitch_mode_combo)

        self.pitch_mode_combo.currentIndexChanged.connect(
            self._on_pitch_mode_changed
        )

        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        self._on_tab_changed(0)

    def install_camera_control(self, control):
        self._camera_control = control
        self.header_layout.addWidget(control)
        control.setToolTip("Velocity view camera mode")
        self._update_header_controls()

    def _update_header_controls(self):
        velocity_selected = self.tab_bar.currentIndex() == 0

        if self._camera_control is not None:
            self._camera_control.setVisible(velocity_selected)

        self.pitch_mode_combo.setVisible(
            not velocity_selected
        )

    def _on_pitch_mode_changed(self, index):
        if self.tab_bar.currentIndex() == 1:
            self._on_tab_changed(1)

    def _placeholder(self, name):
        label = QLabel(f"{name}\nUnder development")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return label

    def _add_view(self, mode_id, label, widget):
        index = self.tab_bar.addTab(label)
        self.tab_bar.setTabData(index, mode_id)
        self.stack.addWidget(widget)
        self._views.append(widget)

    def _on_tab_changed(self, index):
        if not 0 <= index < self.tab_bar.count():
            return

        if index == 0:
            stack_index = 0
            mode_id = "velocity_bars"
        else:
            stack_index = 1 + self.pitch_mode_combo.currentIndex()
            mode_id = self.pitch_mode_combo.currentData()

        self.stack.setCurrentIndex(stack_index)
        self._update_header_controls()
        self.view_mode_changed.emit(mode_id)

    def set_view_mode(self, mode_or_id):
        if mode_or_id in ("velocity_bars", "Velocity"):
            self.tab_bar.setCurrentIndex(0)
            return

        for index in range(self.pitch_mode_combo.count()):
            if mode_or_id in (
                self.pitch_mode_combo.itemData(index),
                self.pitch_mode_combo.itemText(index),
            ):
                self.pitch_mode_combo.setCurrentIndex(index)
                self.tab_bar.setCurrentIndex(1)
                return

    def _dispatch(self, method, *args, **kwargs):
        for view in self._views:
            handler = getattr(view, method, None)
            if callable(handler):
                handler(*args, **kwargs)

    def set_document(self, doc):
        self._dispatch("set_document", doc)

    def set_diagnostics(self, diagnostics):
        self._dispatch("set_diagnostics", diagnostics)

    def set_playhead(self, sec, playing=False):
        self._dispatch(
            "set_playhead", sec, playing=playing
        )

    def set_channel_mix(self, visible, muted, solo):
        self._dispatch(
            "set_channel_mix", visible, muted, solo
        )

    def set_camera_mode(self, mode):
        self.viewport.set_camera_mode(mode)
