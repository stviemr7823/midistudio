"""Owner-thread coordination for background melodic analysis.
Cancellation suppresses delivery; an already running atomic cache job may finish.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import get_ident
from .melodic_working import MelodicRequest, WorkingMelodicEvidence
from .melodic_compact_service import CompactMelodicService

@dataclass(frozen=True)
class AnalysisOutcome:
    status: str
    request: MelodicRequest
    error: Exception | None = None

class MelodicBackground:
    """One worker, one desired request. Poll and accept only on owner thread."""
    def __init__(self, service: CompactMelodicService):
        self._service = service
        self._owner = get_ident()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='melodic')
        self._jobs = {}
        self._desired = None
        self._closed = False

    def _check_owner(self):
        if get_ident() != self._owner:
            raise RuntimeError('Melodic coordinator requires owner thread')

    def _prune(self, keep=None):
        for key, future in list(self._jobs.items()):
            if key != keep and (future.cancel() or future.done()):
                del self._jobs[key]

    def request(self, binding: WorkingMelodicEvidence):
        self._check_owner()
        if self._closed:
            raise RuntimeError('Melodic coordinator closed')
        request = binding.capture()
        key = request.analysis_id
        self._prune(key)
        future = self._jobs.get(key)
        if future is None or future.cancelled():
            future = self._executor.submit(self._service.get_or_analyze, request.data)
            self._jobs[key] = future
        self._desired = (binding, request, future)
        return request

    @property
    def busy(self):
        self._check_owner()
        return self._desired is not None

    def poll(self):
        self._check_owner()
        if self._desired is None:
            self._prune()
            return None
        binding, request, future = self._desired
        if not binding.is_current(request):
            self.cancel()
            return AnalysisOutcome('stale', request)
        if not future.done():
            return None
        self._desired = None
        self._jobs.pop(request.analysis_id, None)
        self._prune()
        try:
            snapshot = future.result()
            accepted = binding.accept(request, snapshot)
        except Exception as exc:
            return AnalysisOutcome('failed', request, exc)
        return AnalysisOutcome('ready' if accepted else 'stale', request)

    def cancel(self):
        self._check_owner()
        desired, self._desired = self._desired, None
        self._prune()
        return AnalysisOutcome('cancelled', desired[1]) if desired else None

    def close(self, *, wait=False):
        self._check_owner()
        if not self._closed:
            self.cancel()
            self._closed = True
            self._executor.shutdown(wait=wait, cancel_futures=True)
            self._jobs.clear()
