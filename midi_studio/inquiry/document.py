"""Immutable working-document capture and lazy inquiry session preparation."""
import hashlib

from .broker import EvidenceBroker
from .protocol import InquiryProtocol
from .session import InquirySession
from midi_studio.midi.source import extract_midi_bytes
from midi_studio.midi.inspection.session import MidiInspection


def capture(owner):
    revision = owner.revision
    fingerprint = owner.fingerprint
    data = owner.working_path.read_bytes()
    if (owner.revision != revision or owner.fingerprint != fingerprint
            or hashlib.sha256(data).hexdigest() != fingerprint):
        raise ValueError('Working document changed during capture')
    return data, f'{id(owner)}:{revision}:{fingerprint}'


class DocumentSession:
    """Prepare only the inquiry-specific extraction, on the inquiry worker."""
    def __init__(self, data, revision, *, melodic_snapshot=None):
        self._data = data
        self._melodic_snapshot = melodic_snapshot
        self._revision = revision
        self._session = None
        self._closed = False

    def ask(self, question, *, revision, trace):
        if self._closed or revision != self._revision:
            raise ValueError('Obsolete document session')
        if self._session is None:
            source = extract_midi_bytes(self._data)
            protocol = InquiryProtocol(
                EvidenceBroker(source.notes, source.measure_map),
                MidiInspection.from_midi(source.raw_midi),
                source_sha256=hashlib.sha256(self._data).hexdigest(),
                source_error_count=len(source.errors), notation_source=source,
                melodic_snapshot=self._melodic_snapshot)
            self._session = InquirySession(protocol, revision=revision)
        return self._session.ask(question, revision=revision, trace=trace)

    @property
    def attachments(self):
        return self._session.attachments if not self._closed and self._session is not None else ()

    def invalidate(self):
        self._closed = True
        self._data = b''
        self._melodic_snapshot = None
        if self._session is not None:
            self._session.invalidate()
            self._session = None
