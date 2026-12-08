import hashlib
from types import SimpleNamespace
import pytest
from midi_studio.inquiry import document


def test_capture_immutable(tmp_path):
    path = tmp_path / 'working.mid'
    path.write_bytes(b'original')
    owner = SimpleNamespace(revision=3, fingerprint=hashlib.sha256(b'original').hexdigest(), working_path=path)
    data, revision = document.capture(owner)
    path.write_bytes(b'changed')
    assert data == b'original' and ':3:' in revision
    with pytest.raises(ValueError):
        document.capture(owner)


def test_lazy_preparation_and_invalidation(monkeypatch):
    calls = []
    def extract(path):
        calls.append(path.read_bytes())
        raise RuntimeError('synthetic extraction failure')
    monkeypatch.setattr(document, 'extract_midi', extract)
    s = document.DocumentSession(b'original', 'revision')
    assert calls == []
    with pytest.raises(ValueError):
        s.ask('question', revision='wrong', trace=[])
    assert calls == []
    with pytest.raises(RuntimeError):
        s.ask('question', revision='revision', trace=[])
    assert calls == [b'original']
    s.invalidate()
    with pytest.raises(ValueError):
        s.ask('question', revision='revision', trace=[])
    assert calls == [b'original']
