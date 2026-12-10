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
from midi_studio.ui.viewport_melodic_analysis import MelodicAnalysisViewport
from midi_studio.ui.viewport_rhythm import RhythmViewport
from midi_studio.ui.viewport_harmony import HarmonyViewport
from midi_studio.ui.performance_window import PerformanceWindow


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
        self.melodic_analysis_view = MelodicAnalysisViewport()
        self.stack.addWidget(self.melodic_analysis_view)
        self._views.append(self.melodic_analysis_view)
        self.rhythm_view = RhythmViewport()
        self._add_view("rhythm", "Rhythm", self.rhythm_view)

        self.harmony_view = HarmonyViewport()
        self._add_view("harmony", "Harmony", self.harmony_view)

        # The Performance Editor is an independent window,
        # but remains a recipient of shared viewport state.
        self.performance_window = PerformanceWindow(self)
        self.performance_view = self.performance_window.workspace
        self._views.append(self.performance_view)

        self.pitch_mode_combo = QComboBox(self)
        self.pitch_mode_combo.addItem(
            "Pitch", "pitch_contour"
        )
        self.pitch_mode_combo.addItem(
            "Melodic Runs", "melodic_runs"
        )
        self.pitch_mode_combo.addItem("Melodic Analysis", "melodic_analysis")
        self.pitch_mode_combo.addItem("Motivic Analysis", "motivic_analysis")
        self.pitch_mode_combo.setCurrentIndex(1)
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
            self.tab_bar.currentIndex() == 1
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
        elif index == 1:
            mode_id = self.pitch_mode_combo.currentData()
            if mode_id in ("melodic_analysis", "motivic_analysis"):
                self.melodic_analysis_view.set_motivic_mode(mode_id == "motivic_analysis")
                stack_index = self.stack.indexOf(self.melodic_analysis_view)
            else:
                stack_index = 1 + self.pitch_mode_combo.currentIndex()
        elif index == 2:
            stack_index = self.stack.indexOf(self.rhythm_view)
            mode_id = "rhythm"
        elif index == 3:
            stack_index = self.stack.indexOf(self.harmony_view)
            mode_id = "harmony"
        else:
            return

        self.harmony_view.set_active(mode_id == "harmony")
        self.stack.setCurrentIndex(stack_index)
        self._update_header_controls()
        self.view_mode_changed.emit(mode_id)

    def set_view_mode(self, mode_or_id):
        if mode_or_id in ("velocity_bars", "Velocity"):
            self.tab_bar.setCurrentIndex(0)
            return

        if mode_or_id in ("rhythm", "Rhythm"):
            self.tab_bar.setCurrentIndex(2)
            return

        if mode_or_id in ("harmony", "Harmony"):
            self.tab_bar.setCurrentIndex(3)
            return

        if mode_or_id in ("performance", "Performance"):
            self.open_performance_editor()
            return

        for index in range(self.pitch_mode_combo.count()):
            if mode_or_id in (
                self.pitch_mode_combo.itemData(index),
                self.pitch_mode_combo.itemText(index),
            ):
                self.pitch_mode_combo.setCurrentIndex(index)
                self.tab_bar.setCurrentIndex(1)
                return

    def open_performance_editor(self):
        self.performance_window.open_editor()

    def _dispatch(self, method, *args, **kwargs):
        for view in self._views:
            handler = getattr(view, method, None)
            if callable(handler):
                handler(*args, **kwargs)

    def set_document(self, doc):
        self._dispatch("set_document", doc)

    def refresh_document(self, doc):
        """Refresh an edited revision in all views."""

        for view in self._views:
            if view is self.performance_view:
                view.refresh_document(doc)

            else:
                handler = getattr(
                    view, "set_document", None
                )

                if callable(handler):
                    handler(doc)

    def refresh_harmony_annotations(self):
        self.harmony_view.refresh_annotations()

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
