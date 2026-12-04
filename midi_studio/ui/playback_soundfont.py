"""Shared SoundFont selector with independent playback and rendering targets."""
from pathlib import Path

from PySide6.QtCore import Signal, Qt, QSignalBlocker
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)
from midi_studio.ui.widgets import FileList


class PlaybackSoundFontBar(QWidget):
    retry_requested = Signal()

    def __init__(self, controller, *, rendering=False):
        super().__init__()
        self.controller = controller
        self.rendering = rendering
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.combo = QComboBox()
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(18)
        self.status = QLabel()
        self.manage_btn = QPushButton("Manage…")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel("Rendering SoundFont:" if rendering else "Playback SoundFont:"))
        row.addWidget(self.combo, 1)
        row.addWidget(self.manage_btn)
        row.addWidget(self.status)
        self.combo.activated.connect(self._select)
        self.manage_btn.clicked.connect(self.manage)
        controller.soundfonts_changed.connect(self.refresh)
        controller.playback_soundfont_changed.connect(self.refresh)
        controller.soundfont_library_changed.connect(self.refresh)
        self.refresh()

    def set_status(self, message):
        self.status.setText(message)

    def selected_paths(self):
        if self.rendering:
            return self.controller.sf_list.items()
        return self.controller.playback_soundfont_paths()

    def refresh(self, _paths=None):
        c = self.controller
        selected = self.selected_paths()
        with QSignalBlocker(self.combo):
            self.combo.clear()
            self.combo.addItem("No SoundFont", "")
            paths = list(dict.fromkeys(c.soundfont_library + selected))
            for path in paths:
                name = Path(path).name
                if sum(Path(p).name == name for p in paths) > 1:
                    name = path
                if not Path(path).is_file():
                    name += " (missing)"
                self.combo.addItem(name, path)
                self.combo.setItemData(self.combo.count()-1, path, Qt.ItemDataRole.ToolTipRole)
            if len(selected) > 1:
                self.combo.addItem(f"Layered stack ({len(selected)} banks)", None)
                self.combo.setCurrentIndex(self.combo.count()-1)
            else:
                self.combo.setCurrentIndex(self.combo.findData(selected[0] if selected else ""))
        self.combo.setToolTip("\n".join(selected) or "Select a SoundFont")
        if not selected:
            self.set_status("No bank selected")
        elif any(not Path(p).is_file() for p in selected):
            self.set_status("SoundFont missing")
        elif self.rendering:
            self.set_status("")

    def _select(self, index):
        path = self.combo.itemData(index)
        if path is None:
            return
        try:
            if self.rendering:
                self.controller.set_render_soundfont(path)
                self.refresh()
            elif path == self.controller.playback_soundfont:
                self.retry_requested.emit()
            else:
                self.set_status("")
                self.controller.set_playback_soundfont(path)
        except ValueError as exc:
            self.refresh()
            self.set_status("SoundFont missing")
            self.status.setToolTip(str(exc))

    def manage(self):
        c = self.controller
        dialog = QDialog(self)
        dialog.setWindowTitle("SoundFont Library")
        dialog.resize(580, 320)
        layout = QVBoxLayout(dialog)
        notice = QLabel("Banks currently selected for playback or rendering are retained. "
                        "Remove them from those configurations first to remove them here.")
        notice.setWordWrap(True)
        layout.addWidget(notice)
        files = FileList("Available SoundFonts", "SoundFonts (*.sf2 *.sf3 *.dls);;All files (*)")
        files.set_items(c.soundfont_library)
        layout.addWidget(files)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            c.soundfont_library = list(dict.fromkeys(
                files.items() + c.sf_list.items() + c.playback_soundfont_paths()
            ))
            c.soundfont_library_changed.emit()
