import threading
import time
import unittest
from types import SimpleNamespace
from midi_studio.engine.melodic_background import MelodicBackground
from midi_studio.engine.melodic_working import MelodicRequest

class Binding:
    def __init__(self, data=b'a'):
        self.data=data; self.rev=0; self.owner=object(); self.accepted=None
    def capture(self):
        return MelodicRequest(self.data,self.rev,self.data.hex(),self.data.hex(),self.owner)
    def is_current(self,r):
        return r._owner is self.owner and r.revision==self.rev and r.data==self.data
    def accept(self,r,s):
        if not self.is_current(r) or s.analysis_id!=r.analysis_id: return False
        self.accepted=s; return True

class Service:
    def __init__(self):
        self.started=threading.Event(); self.release=threading.Event(); self.calls=[]
    def get_or_analyze(self,data):
        self.calls.append((data,threading.get_ident())); self.started.set()
        if not self.release.wait(5): raise TimeoutError('test gate')
        if data==b'error': raise ValueError('bad MIDI')
        return SimpleNamespace(analysis_id=data.hex())

class BackgroundTests(unittest.TestCase):
    def setUp(self):
        self.service=Service(); self.c=MelodicBackground(self.service)
        self.addCleanup(self.c.close,wait=True); self.addCleanup(self.service.release.set)
    def finish(self):
        self.service.release.set(); end=time.monotonic()+5
        while time.monotonic()<end:
            result=self.c.poll()
            if result is not None: return result
            time.sleep(.005)
        self.fail('no outcome')
    def test_dedup_and_owner_delivery(self):
        b=Binding(); self.c.request(b); self.assertTrue(self.service.started.wait(2))
        self.c.request(b); self.assertIsNone(b.accepted); self.assertTrue(self.c.busy)
        self.assertEqual(self.finish().status,'ready'); self.assertIsNotNone(b.accepted)
        self.assertEqual(len(self.service.calls),1); self.assertNotEqual(self.service.calls[0][1],threading.get_ident())
    def test_cancel_and_reuse_running(self):
        b=Binding(); self.c.request(b); self.assertTrue(self.service.started.wait(2))
        self.assertEqual(self.c.cancel().status,'cancelled'); self.assertFalse(self.c.busy)
        self.assertIsNone(self.c.poll()); self.assertIsNone(b.accepted)
        self.c.request(b); self.assertEqual(self.finish().status,'ready'); self.assertEqual(len(self.service.calls),1)
    def test_latest_wins_queued_cancel(self):
        a,b,c=Binding(b'a'),Binding(b'b'),Binding(b'c')
        self.c.request(a); self.assertTrue(self.service.started.wait(2)); self.c.request(b); self.c.request(c)
        self.assertEqual(self.finish().status,'ready'); self.assertIsNone(a.accepted); self.assertIsNone(b.accepted)
        self.assertEqual([x[0] for x in self.service.calls],[b'a',b'c'])
    def test_stale_and_failure(self):
        b=Binding(); self.c.request(b); self.assertTrue(self.service.started.wait(2)); b.rev+=1
        self.assertEqual(self.c.poll().status,'stale'); self.assertIsNone(b.accepted)
        b.data=b'error'; self.c.request(b); outcome=self.finish()
        self.assertEqual(outcome.status,'failed'); self.assertIsInstance(outcome.error,ValueError)
    def test_close_and_thread_guard(self):
        b=Binding(); self.c.request(b); self.assertTrue(self.service.started.wait(2))
        errors=[]
        def other():
            try: self.c.poll()
            except RuntimeError as e: errors.append(e)
        t=threading.Thread(target=other); t.start(); t.join(); self.assertEqual(len(errors),1)
        self.c.close(); self.assertIsNone(self.c.poll()); self.assertIsNone(b.accepted)
        with self.assertRaises(RuntimeError): self.c.request(b)

class RealServiceTests(unittest.TestCase):
    def test_cold_and_warm_owner_thread(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import mido
        from midi_studio.midi.working_copy import WorkingMidi
        from midi_studio.engine.evidence_store import EvidenceStore
        from midi_studio.engine.melodic_compact_service import CompactMelodicService
        from midi_studio.engine.melodic_working import WorkingMelodicEvidence
        from midi_studio.engine import melodic_compact_service as module
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); path=root/'input.mid'; midi=mido.MidiFile(); track=midi.add_track()
            for pitch in (60,62,64,65):
                track.append(mido.Message('note_on',note=pitch,velocity=80))
                track.append(mido.Message('note_off',note=pitch,time=480))
            midi.save(path)
            doc=WorkingMidi(path,cache_root=root)
            c=MelodicBackground(CompactMelodicService(EvidenceStore(root/'cache.db')))
            try:
                b=WorkingMelodicEvidence(doc)
                def finish():
                    end=time.monotonic()+10
                    while time.monotonic()<end:
                        result=c.poll()
                        if result is not None: return result
                        time.sleep(.005)
                    self.fail('no outcome')
                c.request(b); result=finish(); self.assertEqual(result.status,'ready',result.error)
                self.assertFalse(b.current.cache_hit); aid=b.current.analysis_id
                b.clear()
                with patch.object(module,'analyze_melodic',side_effect=AssertionError('unexpected analysis')):
                    c.request(b); result=finish(); self.assertEqual(result.status,'ready',result.error)
                self.assertTrue(b.current.cache_hit); self.assertEqual(b.current.analysis_id,aid)
            finally:
                c.close(wait=True); doc.close()
