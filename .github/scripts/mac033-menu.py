"""Native Qt menu lifetime witness, with isolated settings."""
import os
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from PySide6.QtCore import QSettings, QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication
import shiboken6
from midi_studio.ui.performance_window import PerformanceWindow

with tempfile.TemporaryDirectory(prefix="midistudio-menu-") as tmp:
    app = QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, tmp)
    for i in range(3):
        win = PerformanceWindow()
        win.workspace.enable_compact_editor()
        bar = win.workspace.compact_menu
        menus = win.workspace.compact_submenus
        assert all(shiboken6.isValid(m) for m in menus)
        win.promote_compact_menu()
        win.promote_compact_menu()
        win.show()
        app.processEvents()
        assert win.layout().menuBar() is bar
        assert not bar.isNativeMenuBar()
        assert all(shiboken6.isValid(m) and m.parent() is bar for m in menus)
        assert [a.menu() for a in bar.actions()] == list(menus)
        assert menus[0].actions()[:2] == [win.undo_act, win.redo_act]
        win.close()
        win.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        assert not shiboken6.isValid(win)
        assert not shiboken6.isValid(bar)
        assert all(not shiboken6.isValid(m) for m in menus)
        print(f"Menu lifecycle {i+1}/3: PASS", flush=True)
print("MAC03.3 MENU WITNESS: PASS", flush=True)
