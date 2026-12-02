#!/usr/bin/env python3
"""Application bootstrap for MIDI Studio."""

from __future__ import annotations

import sys

from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

from midi_studio.ui.main_window import MainWindow


def configure_opengl() -> None:
    """Request OpenGL 3.3 Core Profile prior to QApplication creation."""
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(4)
    QSurfaceFormat.setDefaultFormat(fmt)


def main() -> int:
    configure_opengl()
    app = QApplication(sys.argv)
    app.setApplicationName("MIDI Studio")
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())