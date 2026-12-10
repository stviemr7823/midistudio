import unittest
from threading import Event, get_ident
from types import SimpleNamespace
from time import monotonic, sleep
from midi_studio.engine.melodic_projection_background import ProjectionBackground
from midi_studio.engine.melodic_note_projection import NoteProjection

class Binding:
    def __init__(self):
        self.revision = 0
        self.current = SimpleNamespace(source_id="s", analysis_id="a")
    def capture(self):
        return (SimpleNamespace(source_id="s", analysis_id="a", revision=self.revision))
    def is_current(self, request):
        return request.revision == self.revision

class ProjectionDeliveryTests(unittest.TestCase):
    def test_delivery_and_revision(self):
        binding = Binding()
        gate = Event(); started = Event(); calls = []
        def loader(snapshot):
            calls.append(get_ident()); started.set()
            if not gate.wait(5): raise RuntimeError("test timeout")
            return NoteProjection(snapshot.source_id, snapshot.analysis_id, ())
        worker = ProjectionBackground(loader)
        try:
            self.assertTrue(worker.request(binding))
            self.assertTrue(started.wait(5))
            self.assertFalse(worker.request(binding))
            self.assertIsNone(worker.poll())
            binding.revision += 1
            self.assertEqual(worker.poll(), "stale")
            self.assertIsNone(worker.current)
            self.assertTrue(worker.request(binding))
            gate.set()
            deadline = monotonic()+5
            result = None
            while result is None and monotonic()<deadline:
                result = worker.poll(); sleep(.005)
            self.assertEqual(result,"ready")
            self.assertEqual(worker.current.notes,())
            self.assertFalse(worker.request(binding))
            self.assertEqual(len(calls),2)
            self.assertNotIn(get_ident(),calls)
            binding.revision += 1
            self.assertIsNone(worker.current)
        finally:
            gate.set(); worker.close()

    def test_failure_isolated_and_close(self):
        binding = Binding()
        def loader(snapshot): raise ValueError("projection failure")
        worker = ProjectionBackground(loader)
        try:
            worker.request(binding)
            deadline = monotonic()+5
            while monotonic()<deadline:
                try: worker.poll()
                except ValueError: break
                sleep(.005)
            else: self.fail("failure was not delivered")
            self.assertIsNone(worker.current)
            self.assertIsNotNone(binding.current)
        finally: worker.close()
        self.assertIsNone(worker.poll())
        with self.assertRaises(RuntimeError): worker.request(binding)
