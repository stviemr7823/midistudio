"""Owner-thread boundary for melodic evidence of an editable MIDI document.
Workers receive immutable bytes, never the mutable WorkingMidi object.
"""
from dataclasses import dataclass, field
from .melodic_compact_service import CompactMelodicService, CompactSnapshot
from ..midi.working_copy import WorkingMidi


@dataclass(frozen=True)
class MelodicRequest:
    data: bytes = field(repr=False)
    revision: int
    source_id: str
    analysis_id: str
    _owner: object = field(repr=False, compare=False)


class WorkingMelodicEvidence:
    """Use on the WorkingMidi owner thread; no background work or UI hooks."""
    def __init__(self, document: WorkingMidi):
        self.document = document
        self._owner = object()
        self._accepted = None

    def capture(self) -> MelodicRequest:
        data = self.document.working_path.read_bytes()
        source, identity = CompactMelodicService.identities(data)
        return MelodicRequest(data, self.document.revision, source.source_id,
                              identity.analysis_id, self._owner)

    def is_current(self, request: MelodicRequest) -> bool:
        if request._owner is not self._owner:
            return False
        try:
            return (request.revision == self.document.revision and
                    request.source_id == self.document.fingerprint)
        except (RuntimeError, OSError):
            return False

    def accept(self, request: MelodicRequest, snapshot: CompactSnapshot) -> bool:
        if (not self.is_current(request) or
                snapshot.source_id != request.source_id or
                snapshot.analysis_id != request.analysis_id):
            return False
        self._accepted = (request, snapshot)
        return True

    @property
    def current(self) -> CompactSnapshot | None:
        if self._accepted is None:
            return None
        request, snapshot = self._accepted
        if not self.is_current(request):
            self._accepted = None
            return None
        return snapshot

    def clear(self):
        self._accepted = None
