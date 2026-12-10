"""Lifecycle callback qualification without launching the real workbench."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import mido
from midi_studio.ui import main_window as ui
from midi_studio.midi.working_copy import WorkingMidi
from midi_studio.engine import melodic_compact_service as compact

class Harness:
    _cleanup_load_thread = ui.MainWindow._cleanup_load_thread
    _start_melodic_preparation = ui.MainWindow._start_melodic_preparation
    _poll_melodic_preparation = ui.MainWindow._poll_melodic_preparation
    _finish_open_preparation = ui.MainWindow._finish_open_preparation
    _stop_melodic_preparation = ui.MainWindow._stop_melodic_preparation
    def __init__(self, owner):
        self._working_midi = owner
        self._melodic_binding = self._melodic_coordinator = None
        self._melodic_preparing = False
        self._melodic_start_pending = True
        self._melodic_timer = Mock()
        self._load_thread = Mock()
        self._load_worker = Mock()
        self._preparation_dialog = Mock()
        self._require_gui_thread = Mock()
        self.log = Mock()
        self.active_doc = object()
        self.playback_soundfont_bar = Mock()
        self.analyze_composition_act = Mock()
        self._update_patch_controls = Mock()

class LifecycleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        root = Path(tmp.name); self.db = root/'cache.db'
        midi = mido.MidiFile(); track = midi.add_track()
        for n in (60,62,64,65):
            track.append(mido.Message('note_on',note=n,velocity=80))
            track.append(mido.Message('note_off',note=n,time=480))
        path = root/'input.mid'; midi.save(path)
        owner = WorkingMidi(path,cache_root=root); self.addCleanup(owner.close)
        self.w = Harness(owner)
        dbpatch = patch.object(ui,'default_database',return_value=self.db)
        dbpatch.start(); self.addCleanup(dbpatch.stop)
        self.addCleanup(self.shutdown)
    def shutdown(self):
        c = self.w._melodic_coordinator
        if c is not None: c.close(wait=True)
        self.w._stop_melodic_preparation()
    def finish(self):
        end = time.monotonic()+15
        while self.w._melodic_preparing and time.monotonic()<end:
            self.w._poll_melodic_preparation(); time.sleep(.01)
        self.assertFalse(self.w._melodic_preparing)
    def test_cold_and_warm_dialog_lifetime(self):
        dialog = self.w._preparation_dialog
        self.w._cleanup_load_thread()
        self.assertIsNone(self.w._load_thread)
        self.assertTrue(self.w._melodic_preparing)
        dialog.accept.assert_not_called()
        self.finish(); dialog.accept.assert_called_once()
        self.assertFalse(self.w._melodic_binding.current.cache_hit)
        self.w._melodic_start_pending = True
        self.w._preparation_dialog = Mock()
        with patch.object(compact,'analyze_melodic',side_effect=AssertionError('warm detector called')):
            self.w._cleanup_load_thread(); self.finish()
        self.assertTrue(self.w._melodic_binding.current.cache_hit)
    def test_failure_nonfatal(self):
        doc = self.w.active_doc
        with patch.object(ui._WorkerMelodicService,'get_or_analyze',side_effect=ValueError('failure')):
            self.w._cleanup_load_thread(); self.finish()
        self.assertIs(self.w.active_doc,doc)
        self.assertIsNone(self.w._melodic_binding)
        self.w.analyze_composition_act.setEnabled.assert_called_with(True)
    def test_failed_primary_cleanup_preserves_binding(self):
        self.w._melodic_start_pending = False
        binding = object(); self.w._melodic_binding = binding
        self.w._cleanup_load_thread()
        self.assertIs(self.w._melodic_binding,binding)
        self.assertIsNone(self.w._melodic_coordinator)
        self.assertFalse(self.db.exists())
    def test_shutdown_suppresses_delivery(self):
        import threading
        started = threading.Event(); release = threading.Event()
        def delayed(*args):
            started.set(); release.wait(5); raise ValueError('late')
        with patch.object(ui._WorkerMelodicService,'get_or_analyze',side_effect=delayed):
            self.w._cleanup_load_thread(); c = self.w._melodic_coordinator
            try:
                self.assertTrue(started.wait(2)); self.w._stop_melodic_preparation()
                self.w._poll_melodic_preparation()
                self.assertIsNone(self.w._melodic_binding)
                self.assertIsNone(self.w._melodic_coordinator)
                self.assertFalse(self.w._melodic_preparing)
            finally:
                release.set(); c.close(wait=True)
