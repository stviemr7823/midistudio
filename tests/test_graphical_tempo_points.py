"""GUI point editing qualification using the accepted contour fixture."""
from unittest.mock import patch
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from test_tempo_contour import app, owner, workspace, window, point
from midi_studio.ui.main_window import MainWindow
from midi_studio.midi.tempo_points import explicit_tempo_points
import mido
import pytest

@pytest.fixture
def editor(workspace, window):
    workspace.point_source_requested.connect(lambda: MainWindow._load_point_source(window))
    workspace.point_edit_requested.connect(lambda req: MainWindow._edit_tempo_point(window, req))
    workspace.canvas.clear_selection()
    workspace.edit_points_button.setChecked(True)
    return workspace

def test_select_without_mutation(editor, owner):
    canvas = editor.canvas
    p = canvas._point_position(canvas._explicit_points[0]).toPoint()
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=p)
    assert canvas._point_selected is not None
    assert owner.revision == 0

def test_insert_without_passage(editor, owner):
    with patch.object(MainWindow, '_refresh_after_transaction'):
        QTest.mouseDClick(editor.canvas, Qt.MouseButton.LeftButton, pos=point(editor, 1920, 80))
    assert owner.undo_label == 'Insert Tempo Point'
    assert len(explicit_tempo_points(mido.MidiFile(owner.working_path))) == 2

def test_vertical_drag_preserves_tick(editor, owner):
    canvas = editor.canvas
    p = canvas._point_position(canvas._explicit_points[0]).toPoint()
    destination = p + QPoint(0, 12)
    with patch.object(MainWindow, '_refresh_after_transaction'):
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=p)
        QTest.mouseMove(canvas, destination)
        assert owner.revision == 0
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=destination)
    assert owner.undo_label == 'Move Tempo Point'
    assert explicit_tempo_points(mido.MidiFile(owner.working_path))[0].tick == 0

def test_delete(editor, owner):
    canvas = editor.canvas
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=canvas._point_position(canvas._explicit_points[0]).toPoint())
    with patch.object(MainWindow, '_refresh_after_transaction'):
        QTest.keyClick(canvas, Qt.Key.Key_Delete)
    assert owner.undo_label == 'Delete Tempo Point'
    assert not explicit_tempo_points(mido.MidiFile(owner.working_path))

def test_escape(editor, owner):
    canvas = editor.canvas
    p = canvas._point_position(canvas._explicit_points[0]).toPoint()
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=p)
    QTest.mouseMove(canvas, p + QPoint(0,12))
    QTest.keyClick(canvas, Qt.Key.Key_Escape)
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=p + QPoint(0,12))
    assert owner.revision == 0
    assert canvas._tempo_preview is None

def test_stale_source(editor, window, owner):
    canvas = editor.canvas
    token = canvas._point_token
    owner.edit(lambda midi: midi.tracks[0].insert(0, mido.MetaMessage('text', text='changed')))
    MainWindow._edit_tempo_point(window, (token, 'delete', canvas._explicit_points[0], None, None, True))
    assert owner.revision == 1
    assert window._tempo_pending is None
