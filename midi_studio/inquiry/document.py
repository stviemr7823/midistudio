"""Immutable working-document capture and lazy inquiry session preparation."""
import hashlib
import tempfile
from pathlib import Path

from .broker import EvidenceBroker
from .protocol import InquiryProtocol
from .session import InquirySession
from midi_studio.midi.source import extract_midi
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
    def __init__(self, data, revision):
        self._data = data
        self._revision = revision
        self._session = None
        self._closed = False

    def ask(self, question, *, revision, trace):
        if self._closed or revision != self._revision:
            raise ValueError('Obsolete document session')
        if self._session is None:
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'composition.mid'
                path.write_bytes(self._data)
                source = extract_midi(path)
            protocol = InquiryProtocol(
                EvidenceBroker(source.notes, source.measure_map),
                MidiInspection.from_midi(source.raw_midi),
                source_sha256=hashlib.sha256(self._data).hexdigest(),
                source_error_count=len(source.errors))
            self._session = InquirySession(protocol, revision=revision)
        return self._session.ask(question, revision=revision, trace=trace)

    def invalidate(self):
        self._closed = True
        self._data = b''
        if self._session is not None:
            self._session.invalidate()
            self._session = None
