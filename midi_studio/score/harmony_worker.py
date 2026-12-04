"""Single-owner background measure evaluation with a bounded polling mailbox.

The caller polls on its own thread; the worker never invokes GUI callbacks.
A document factory must capture stable inputs and construct its evaluator on
the worker thread. Only the latest document and request set are retained.
"""
from __future__ import annotations

from dataclasses import dataclass
from operator import index as integer_index
from threading import Condition, Thread
from typing import Callable


@dataclass(frozen=True, slots=True)
class HarmonyDelivery:
    generation: int
    measure_index: int | None
    result: object = None
    error: str | None = None


class HarmonyWorker:
    def __init__(self, *, max_requests=32):
        self._limit = integer_index(max_requests)
        if self._limit <= 0:
            raise ValueError('max_requests must be positive')
        self._condition = Condition()
        self._generation = 0
        self._factory = None
        self._count = 0
        self._wanted = ()
        self._done = set()
        self._mailbox = {}
        self._closed = False
        self._thread = Thread(target=self._run, name='measure-harmony', daemon=True)
        self._thread.start()

    def _require_open(self):
        if self._closed:
            raise RuntimeError('Harmony worker is closed')

    def open_document(self, factory: Callable, measure_count: int) -> int:
        count = integer_index(measure_count)
        if count < 0 or not callable(factory):
            raise ValueError('Invalid document')
        with self._condition:
            self._require_open()
            self._generation += 1
            self._factory = factory
            self._count = count
            self._wanted = ()
            self._done.clear()
            self._mailbox.clear()
            self._condition.notify_all()
            return self._generation

    def request(self, generation: int, indices) -> bool:
        """Replace pending work in priority order; duplicates are ignored.

        Previously delivered measures remaining in the request are not repeated.
        A caller needing a retry can remove and then re-request that measure.
        """
        with self._condition:
            self._require_open()
            if generation != self._generation or self._factory is None:
                return False
            wanted = []
            seen = set()
            for value in indices:
                i = integer_index(value)
                if not 0 <= i < self._count:
                    raise IndexError('Measure index outside score')
                if i not in seen:
                    wanted.append(i)
                    seen.add(i)
                    if len(wanted) == self._limit:
                        break
            self._wanted = tuple(wanted)
            self._done.intersection_update(seen)
            self._mailbox = {i: v for i, v in self._mailbox.items()
                             if i is None or i in seen}
            self._condition.notify_all()
            return True

    def poll(self, generation: int) -> tuple[HarmonyDelivery, ...]:
        with self._condition:
            if self._closed or generation != self._generation:
                return ()
            results = tuple(self._mailbox.values())
            self._mailbox.clear()
            return results

    def close(self, timeout: float | None = 0.0) -> bool:
        """Stop accepting work; return whether the worker has actually exited.

        An in-flight classifier cannot be interrupted. Call again to check/join.
        No results are published after close. The GUI must not block on join.
        """
        with self._condition:
            self._closed = True
            self._factory = None
            self._wanted = ()
            self._done.clear()
            self._mailbox.clear()
            self._condition.notify_all()
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def _run(self):
        generation = -1
        evaluator = None
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._closed or (
                    self._factory is not None and (
                        generation != self._generation or
                        (evaluator is not None and any(
                            i not in self._done for i in self._wanted)))))
                if self._closed:
                    return
                if generation != self._generation:
                    generation = self._generation
                    factory = self._factory
                    i = None
                else:
                    factory = None
                    i = next(i for i in self._wanted if i not in self._done)
            if factory is not None:
                evaluator = None
                try:
                    evaluator = factory()
                    if not callable(getattr(evaluator, 'evaluate', None)):
                        raise TypeError('Factory must return an evaluator')
                except Exception as exc:
                    evaluator = None
                    with self._condition:
                        if not self._closed and generation == self._generation:
                            self._mailbox[None] = HarmonyDelivery(
                                generation, None, error=f'{type(exc).__name__}: {exc}')
                continue
            try:
                delivery = HarmonyDelivery(generation, i, evaluator.evaluate(i))
            except Exception as exc:
                delivery = HarmonyDelivery(generation, i, error=f'{type(exc).__name__}: {exc}')
            with self._condition:
                if not self._closed and generation == self._generation and i in self._wanted:
                    self._done.add(i)
                    self._mailbox[i] = delivery
