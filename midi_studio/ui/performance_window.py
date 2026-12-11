"""Independent, non-modal Performance Editor window.

The window owns presentation only. Document and playback
state continue to arrive through the application's shared
viewport dispatch mechanism.
"""

from PySide6.QtCore import Qt, QSettings
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QHBoxLayout,
    QToolButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from midi_studio.ui.transport_bar import TransportBar
from midi_studio.ui.event_map_view import EventMapView

from midi_studio.ui.viewport_performance import (
    PerformanceViewport,
)


class PerformanceWindow(QWidget):
    GEOMETRY_KEY = "performance_editor/window_geometry"

    def __init__(self, parent=None):
        super().__init__(
            parent,
            Qt.WindowType.Window,
        )

        self.setWindowTitle(
            "MIDI Studio — Performance Editor"
        )

        self.setWindowModality(
            Qt.WindowModality.NonModal
        )

        self.setAttribute(
            Qt.WidgetAttribute.WA_DeleteOnClose,
            False,
        )

        self.resize(1100, 700)
        self.setMinimumSize(640, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        self.transport = TransportBar()
        layout.addWidget(self.transport)

        history_row = QHBoxLayout()

        self.undo_act = QAction("Undo", self)
        self.undo_act.setShortcut(
            QKeySequence("Ctrl+Z")
        )
        self.undo_act.setShortcutContext(
            Qt.ShortcutContext.WindowShortcut
        )
        self.undo_act.setEnabled(False)

        self.redo_act = QAction("Redo", self)
        self.redo_act.setShortcuts([
            QKeySequence("Ctrl+Shift+Z"),
            QKeySequence("Ctrl+Y"),
        ])
        self.redo_act.setShortcutContext(
            Qt.ShortcutContext.WindowShortcut
        )
        self.redo_act.setEnabled(False)

        self.addAction(self.undo_act)
        self.addAction(self.redo_act)

        self.undo_button = QToolButton(self)
        self.undo_button.setDefaultAction(
            self.undo_act
        )

        self.redo_button = QToolButton(self)
        self.redo_button.setDefaultAction(
            self.redo_act
        )

        history_row.addWidget(
            self.undo_button
        )

        history_row.addWidget(
            self.redo_button
        )

        history_row.addStretch(1)

        self.transport.layout().insertWidget(2, self.undo_button)
        self.transport.layout().insertWidget(3, self.redo_button)

        self.workspace = PerformanceViewport(self)

        self.event_map_view = EventMapView(self)

        self.tabs = QTabWidget(self)

        self.tabs.addTab(
            self.workspace, "Performance"
        )

        self.tabs.addTab(
            self.event_map_view, "Event Map"
        )

        layout.addWidget(self.tabs, 1)

        self.workspace.event_map_document_changed.connect(
            self.event_map_view.invalidate_document
        )

        geometry = QSettings("midi_studio", "midi_studio").value(
            self.GEOMETRY_KEY
        )

        if geometry is not None:
            self.restoreGeometry(geometry)

    def promote_compact_menu(self):
        menu = self.workspace.compact_menu
        edit = self.workspace.compact_submenus[0]
        # Install history actions while the menu is still in its original layout.
        if self.undo_act in edit.actions():
            return
        first = edit.actions()[0]
        edit.insertAction(first, self.undo_act)
        edit.insertAction(first, self.redo_act)
        edit.insertSeparator(first)
        self.workspace.layout().removeWidget(menu)
        menu.setParent(self)
        self.layout().setMenuBar(menu)

    def set_history_state(
        self,
        can_undo,
        can_redo,
        undo_text,
        redo_text,
    ):
        # Preserve concise transport button labels.
        # The transaction description remains available
        # in tooltips.
        self.undo_act.setText("Undo")
        self.redo_act.setText("Redo")

        self.undo_act.setToolTip(undo_text)
        self.redo_act.setToolTip(redo_text)

        self.undo_act.setEnabled(can_undo)
        self.redo_act.setEnabled(can_redo)

    def open_editor(self):
        if self.isMinimized():
            self.setWindowState(
                self.windowState()
                & ~Qt.WindowState.WindowMinimized
            )

        self.show()
        self.raise_()
        self.activateWindow()

    def save_window_geometry(self):
        QSettings("midi_studio", "midi_studio").setValue(
            self.GEOMETRY_KEY,
            self.saveGeometry(),
        )

    def closeEvent(self, event):
        self.save_window_geometry()

        # Retain viewport and document state for reopening.
        super().closeEvent(event)
