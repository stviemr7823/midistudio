import tempfile
import time
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import mido
from midi_studio.ui import main_window as ui
from midi_studio.midi.working_copy import WorkingMidi
from midi_studio.engine import melodic_compact_service as compact

class Harness:
    _request_melodic_edit = ui.MainWindow._request_melodic_edit
    _poll_melodic_preparation = ui.MainWindow._poll_melodic_preparation
    _finish_open_preparation = ui.MainWindow._finish_open_preparation
    _stop_melodic_preparation = ui.MainWindow._stop_melodic_preparation
    def __init__(self, owner):
        self._working_midi = owner
        self._melodic_binding = self._melodic_coordinator = None
        self._melodic_preparing = self._melodic_edit_pending = False
        self._melodic_start_pending = False
        self._melodic_timer = Mock()
        self._require_gui_thread = Mock()
        self._preparation_dialog = None
        self.log = Mock()
        self.active_doc = object()
        self.playback_soundfont_bar = Mock()
        self.analyze_composition_act = Mock()
        self._update_patch_controls = Mock()

class EditLifecycleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        midi = mido.MidiFile(); track = midi.add_track()
        track.append(mido.Message('program_change', program=40))
        for n in (60,62,64,65):
            track.append(mido.Message('note_on',note=n,velocity=80))
            track.append(mido.Message('note_off',note=n,time=480))
        path = self.root/'input.mid'; midi.save(path)
        self.owner = WorkingMidi(path,cache_root=self.root)
        self.addCleanup(self.owner.close)
        self.w = Harness(self.owner)
        db = patch.object(ui,'default_database',return_value=self.root/'cache.db')
        db.start(); self.addCleanup(db.stop)
        self.addCleanup(self.shutdown)
    def shutdown(self):
        if self.w._melodic_coordinator is not None:
            self.w._melodic_coordinator.close(wait=True)
        self.w._stop_melodic_preparation()
    def request(self):
        self.w._request_melodic_edit(self.owner)
        self.assertFalse(self.w._melodic_preparing)
    def finish(self):
        end = time.monotonic()+15
        while self.w._melodic_edit_pending and time.monotonic()<end:
            self.w._poll_melodic_preparation(); time.sleep(.01)
        self.assertFalse(self.w._melodic_edit_pending)
    def edit(self, program):
        self.assertTrue(self.owner.edit(lambda midi: setattr(midi.tracks[0][0],'program',program)))
        self.request()
    def test_nonmodal_and_cache_reuse(self):
        self.request(); self.finish()
        original = self.w._melodic_binding.current
        self.edit(71); self.assertIsNone(self.w._melodic_binding.current); self.finish()
        edited = self.w._melodic_binding.current
        self.assertNotEqual(original.analysis_id,edited.analysis_id)
        with patch.object(compact,'analyze_melodic',side_effect=AssertionError('warm detector called')):
            self.owner.undo(); self.request(); self.finish()
            self.assertEqual(self.w._melodic_binding.current.analysis_id,original.analysis_id)
            self.owner.redo(); self.request(); self.finish()
            self.assertEqual(self.w._melodic_binding.current.analysis_id,edited.analysis_id)
            self.owner.revert(); self.request(); self.finish()
            self.assertEqual(self.w._melodic_binding.current.analysis_id,original.analysis_id)
        self.w.playback_soundfont_bar.setEnabled.assert_not_called()
        self.w.analyze_composition_act.setEnabled.assert_not_called()
        self.w._update_patch_controls.assert_not_called()
    def test_rapid_edits_and_undo(self):
        self.request(); self.finish()
        first = self.w._melodic_binding.current
        started = threading.Event(); release = threading.Event()
        original = ui._WorkerMelodicService.get_or_analyze
        def delayed(service,data):
            started.set(); release.wait(5); return original(service,data)
        with patch.object(ui._WorkerMelodicService,'get_or_analyze',delayed):
            try:
                self.edit(71); self.assertTrue(started.wait(2))
                self.edit(72); self.owner.undo(); self.request()
                self.owner.undo(); self.request()
                self.assertIsNone(self.w._melodic_binding.current)
            finally: release.set()
            self.finish()
        self.assertEqual(self.w._melodic_binding.current.analysis_id,first.analysis_id)
    def test_failed_open_cleanup_keeps_edit_polling(self):
        self.request(); self.w._melodic_timer.reset_mock()
        self.w._finish_open_preparation()
        self.w._melodic_timer.stop.assert_not_called()
        self.finish(); self.assertIsNotNone(self.w._melodic_binding.current)
    def test_failure_and_recovery(self):
        self.request(); self.finish()
        with patch.object(ui._WorkerMelodicService,'get_or_analyze',side_effect=ValueError('failure')):
            self.edit(71); self.finish()
        self.assertIsNone(self.w._melodic_binding)
        self.edit(72); self.finish(); self.assertIsNotNone(self.w._melodic_binding.current)
    def test_unchanged_and_save(self):
        self.request(); self.finish(); snapshot=self.w._melodic_binding.current
        self.assertFalse(self.owner.edit(lambda midi: None))
        self.owner.save(self.owner.plan_save(self.root/'saved.mid'))
        with patch.object(self.w._melodic_coordinator,'request',side_effect=AssertionError('unneeded request')):
            self.request()
        self.assertIs(self.w._melodic_binding.current,snapshot)
