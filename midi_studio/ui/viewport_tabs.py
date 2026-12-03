"""Independent musical views sharing document and playback state."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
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
        self._add_view(
            "melodic_runs", "Melodic Runs",
            MelodicViewport()
        )

        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        self._on_tab_changed(0)

    def install_camera_control(self, control):
        self.header_layout.addWidget(control)
        control.setToolTip("Velocity view camera mode")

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
        if not 0 <= index < len(self._views):
            return
        self.stack.setCurrentIndex(index)
        self.view_mode_changed.emit(
            self.tab_bar.tabData(index)
        )

    def set_view_mode(self, mode_or_id):
        for index in range(self.tab_bar.count()):
            if mode_or_id in (
                self.tab_bar.tabData(index),
                self.tab_bar.tabText(index),
            ):
                self.tab_bar.setCurrentIndex(index)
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
