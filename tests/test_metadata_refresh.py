import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import mido
from PySide6.QtWidgets import QApplication
from midi_studio.ui import main_window as main
from midi_studio.ui.analysis_panel import AnalysisPanel, _overview_html
from midi_studio.midi.working_copy import WorkingMidi
from midi_studio.midi.metadata import read_metadata
from midi_studio.engine.midi_reader import analyze_midi


class MetadataRefreshTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_working_edit_refreshes_real_panel(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'piece.mid'
            midi = mido.MidiFile(type=1)
            track = midi.add_track()
            track.append(mido.MetaMessage('track_name', name='Old title'))
            track.append(mido.MetaMessage('text', text='Composer: Old author'))
            track.append(mido.Message('note_on', note=60, velocity=64))
            track.append(mido.Message('note_off', note=60, time=480))
            midi.save(path)
            original = path.read_bytes()
            with WorkingMidi(path) as owner:
                panel = AnalysisPanel()
                doc = analyze_midi(owner.working_path)
                panel.set_document(doc)
                fake = SimpleNamespace(
                    _metadata_allowed=lambda: True, _working_midi=owner,
                    active_doc=doc, live_player=Mock(), sf_stack=None,
                    batch_runner=Mock(), setWindowTitle=Mock(),
                    _prepare_live_playback=lambda doc: True,
                    viewport_tabs=Mock(), channel_panel=Mock(), analysis_panel=panel,
                    tabs=Mock(), log=Mock(), _refresh_diagnostics=Mock(),
                    _seek_playback=Mock(), _update_patch_controls=Mock())
                fake.live_player.current_tick.return_value = 0
                with patch.object(main.QMessageBox, 'warning') as warning:
                    main.MainWindow._apply_metadata(fake, {'title':'New <title>', 'composer':'New author', 'comments':'New comment'})
                    warning.assert_not_called()
                self.assertTrue(owner.dirty)
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(read_metadata(mido.MidiFile(owner.working_path)).composer, 'New author')
                self.assertIn('New <title>', panel.brief_view.toPlainText())
                self.assertIn('New author', panel.brief_view.toPlainText())
                self.assertIn('New comment', panel.brief_view.toPlainText())
                self.assertNotIn('Old author', panel.brief_view.toPlainText())
                html = _overview_html(fake.active_doc)
                self.assertLess(html.index('New &lt;title&gt;'), html.index('<h3>Observations</h3>'))
                self.assertLess(html.index('New author'), html.index('<h3>Observations</h3>'))
                panel.technical_chk.setChecked(True)
                self.assertIn('New comment', panel.brief_view.toPlainText())
                self.assertIsNone(fake.active_doc.prepared_analysis)
                panel.close()
