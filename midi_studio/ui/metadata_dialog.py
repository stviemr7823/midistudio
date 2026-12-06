"""Small editor for recognized descriptive MIDI metadata."""
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout,
                               QLabel, QLineEdit, QPlainTextEdit, QVBoxLayout)
from PySide6.QtCore import Qt


class MetadataDialog(QDialog):
    FIELDS = ("title", "composer", "arranger", "copyright", "date", "comments")

    def __init__(self, metadata, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit MIDI Metadata")
        self.setMinimumWidth(440)
        self._original = metadata
        self.fields = {}
        layout = QVBoxLayout(self)
        form = QFormLayout()
        for key in self.FIELDS:
            if key == "comments":
                field = QPlainTextEdit()
                field.setPlainText(getattr(metadata, key))
                field.setMaximumHeight(120)
            else:
                field = QLineEdit(getattr(metadata, key))
            self.fields[key] = field
            form.addRow(key.capitalize(), field)
        layout.addLayout(form)
        notice = QLabel("Changes apply to the working MIDI. The original file is preserved.")
        notice.setWordWrap(True)
        notice.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(notice)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                   QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def changes(self):
        result = {}
        for key, field in self.fields.items():
            value = field.toPlainText() if key == "comments" else field.text()
            if value != getattr(self._original, key):
                result[key] = value
        return result
