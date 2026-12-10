"""Owner-thread delivery of read-only melodic display projections."""
from concurrent.futures import ThreadPoolExecutor
from threading import get_ident
from .melodic_note_projection import load_note_projection

class ProjectionBackground:
    def __init__(self, loader=load_note_projection):
        self._owner = get_ident()
        self._loader = loader
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="melodic-display")
        self._pending = None
        self._accepted = None
        self._closed = False

    def _check(self):
        if get_ident() != self._owner:
            raise RuntimeError("Projection coordinator requires owner thread")

    def request(self, binding):
        self._check()
        if self._closed:
            raise RuntimeError("Projection coordinator closed")
        snapshot = binding.current
        if snapshot is None:
            self.clear()
            return False
        request = binding.capture()
        if (request.source_id, request.analysis_id) != (snapshot.source_id, snapshot.analysis_id):
            self.clear()
            return False
        for existing in (self._pending, self._accepted):
            if existing and existing[0] is binding and existing[1] == request:
                return False
        self.clear()
        self._pending = (binding, request, self._executor.submit(self._loader, snapshot))
        return True

    def poll(self):
        self._check()
        if self._pending is None:
            return None
        binding, request, future = self._pending
        if not binding.is_current(request):
            self.clear()
            return "stale"
        if not future.done():
            return None
        self._pending = None
        projection = future.result()
        if (projection is None or (projection.source_id, projection.analysis_id)
                != (request.source_id, request.analysis_id)):
            raise ValueError("Incompatible display projection")
        self._accepted = (binding, request, projection)
        return "ready"

    @property
    def current(self):
        self._check()
        if self._accepted:
            binding, request, projection = self._accepted
            if binding.is_current(request):
                return projection
            self._accepted = None
        return None

    def clear(self):
        self._check()
        if self._pending:
            self._pending[2].cancel()
        self._pending = self._accepted = None

    def close(self):
        self._check()
        if not self._closed:
            self.clear()
            self._closed = True
            self._executor.shutdown(wait=False, cancel_futures=True)
