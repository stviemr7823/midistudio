import threading
import time
import unittest

from midi_studio.score.harmony_worker import HarmonyWorker


class Evaluator:
    def __init__(self, calls, gate=None, entered=None, fail=None):
        self.calls = calls
        self.gate = gate
        self.entered = entered
        self.fail = fail

    def evaluate(self, i):
        self.calls.append((i, threading.get_ident()))
        if self.entered is not None:
            self.entered.set()
            if not self.gate.wait(5):
                raise RuntimeError('test gate timed out')
        if i == self.fail:
            raise ValueError('test failure')
        return i * 10


class HarmonyWorkerTests(unittest.TestCase):
    def worker(self, **kw):
        worker = HarmonyWorker(**kw)
        self.addCleanup(lambda: self.assertTrue(worker.close(6)))
        return worker

    def gate(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        return gate

    def collect(self, worker, generation, count):
        results = []
        until = time.monotonic() + 5
        while len(results) < count and time.monotonic() < until:
            results.extend(worker.poll(generation))
            if len(results) < count:
                time.sleep(.002)
        self.assertEqual(len(results), count)
        return results

    def test_priority_dedup_and_bound(self):
        w = self.worker(max_requests=3)
        calls = []
        g = w.open_document(lambda: Evaluator(calls), 10)
        self.assertTrue(w.request(g, [4, 4, 2, 6, 8]))
        results = self.collect(w, g, 3)
        self.assertEqual([r.measure_index for r in results], [4,2,6])
        self.assertEqual([r.result for r in results], [40,20,60])
        self.assertEqual([i for i, _ in calls], [4,2,6])

    def test_factory_and_evaluation_off_caller_thread(self):
        w = self.worker()
        calls, owners = [], []
        def factory():
            owners.append(threading.get_ident())
            return Evaluator(calls)
        g = w.open_document(factory, 1)
        w.request(g, [0])
        self.collect(w, g, 1)
        self.assertEqual(owners, [calls[0][1]])
        self.assertNotEqual(owners[0], threading.get_ident())

    def test_seek_replaces_pending_and_discards_obsolete_result(self):
        w = self.worker()
        gate, entered = self.gate(), threading.Event()
        calls = []
        g = w.open_document(lambda: Evaluator(calls, gate, entered), 20)
        w.request(g, [0,1,2])
        self.assertTrue(entered.wait(5))
        w.request(g, [9,8])
        gate.set()
        self.assertEqual([r.measure_index for r in self.collect(w,g,2)], [9,8])
        self.assertEqual([i for i,_ in calls], [0,9,8])

    def test_document_replacement(self):
        w = self.worker()
        gate, entered = self.gate(), threading.Event()
        old, new = [], []
        g1 = w.open_document(lambda: Evaluator(old,gate,entered), 3)
        w.request(g1,[0,1])
        self.assertTrue(entered.wait(5))
        g2 = w.open_document(lambda: Evaluator(new), 3)
        self.assertFalse(w.request(g1,[2]))
        w.request(g2,[0])
        gate.set()
        r = self.collect(w,g2,1)[0]
        self.assertEqual(r.generation,g2)
        self.assertEqual(w.poll(g1),())
        self.assertEqual([i for i,_ in old],[0])
        self.assertEqual([i for i,_ in new],[0])

    def test_retained_request_not_repeated(self):
        w = self.worker()
        calls = []
        g = w.open_document(lambda: Evaluator(calls), 3)
        w.request(g,[0])
        self.collect(w,g,1)
        w.request(g,[0,1])
        self.assertEqual(self.collect(w,g,1)[0].measure_index,1)
        self.assertEqual([i for i,_ in calls],[0,1])

    def test_evaluation_error_and_retry(self):
        w = self.worker()
        calls = []
        g = w.open_document(lambda: Evaluator(calls,fail=0),2)
        w.request(g,[0,1])
        a,b = self.collect(w,g,2)
        self.assertIn('ValueError',a.error)
        self.assertEqual(b.result,10)
        w.request(g,[1])
        w.request(g,[0,1])
        self.assertIsNotNone(self.collect(w,g,1)[0].error)

    def test_factory_error_and_recovery(self):
        w = self.worker()
        def bad(): raise ValueError('factory error')
        g = w.open_document(bad,1)
        w.request(g,[0])
        r = self.collect(w,g,1)[0]
        self.assertIsNone(r.measure_index)
        self.assertIn('factory error',r.error)
        g = w.open_document(lambda: Evaluator([]),1)
        w.request(g,[0])
        self.assertEqual(self.collect(w,g,1)[0].result,0)

    def test_nonblocking_close_inflight(self):
        w = self.worker()
        gate, entered = self.gate(), threading.Event()
        calls = []
        g = w.open_document(lambda: Evaluator(calls,gate,entered),2)
        w.request(g,[0,1])
        self.assertTrue(entered.wait(5))
        self.assertFalse(w.close())
        self.assertEqual(w.poll(g),())
        with self.assertRaises(RuntimeError): w.request(g,[1])
        gate.set()
        self.assertTrue(w.close(5))
        self.assertEqual([i for i,_ in calls],[0])

    def test_validation(self):
        with self.assertRaises(ValueError): HarmonyWorker(max_requests=0)
        w = self.worker()
        g = w.open_document(lambda: Evaluator([]),1)
        with self.assertRaises(IndexError): w.request(g,[1])
        self.assertFalse(w.request(g-1,[0]))
