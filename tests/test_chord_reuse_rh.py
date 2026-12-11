"""RH04.2a.2: scope, failure isolation and harmonic equivalence."""
from itertools import combinations
from types import SimpleNamespace
import builtins
import pytest
from midi_studio.score import harmony
from midi_studio.score.consonance import consonance_profiles
from midi_studio.score._chord_reuse import ChordReuse


def vertical(pitches, index=0):
    return SimpleNamespace(pitches=pitches, pitch_classes=tuple(sorted({p % 12 for p in pitches})),
                           bass_pitch=min(pitches), start_tick=index*120, end_tick=(index+1)*120)


def test_reuse_consumed_once():
    calls = []
    def constructor(pitches):
        calls.append(tuple(pitches))
        return object()
    cache = ChordReuse()
    pitches = (48, 52, 55)
    first = cache.factory(constructor)(list(pitches))
    assert cache.take(pitches, constructor) is first
    assert len(calls) == 1
    assert cache.take(pitches, constructor) is not first
    assert len(calls) == 2


def test_failed_classification_discards(monkeypatch):
    class Broken:
        def __init__(self, pitches):
            self.pitches = [SimpleNamespace(midi=p) for p in pitches]
        def root(self):
            raise ValueError("deliberate failure")
    monkeypatch.setattr(harmony, '_load_library', lambda: ('test', Broken))
    cache = ChordReuse()
    pitches = (48, 52, 55)
    result = harmony.classify_verticals([vertical(pitches)], chord_cache=cache)
    assert result.observations[0].status == harmony.HarmonyStatus.CLASSIFICATION_FAILED
    fresh = object()
    assert cache.take(pitches, lambda p: fresh) is fresh


def test_analysis_isolation_and_exact_keys():
    first, second = ChordReuse(), ChordReuse()
    a, b = (48, 52, 55), (52, 55, 60)
    original = first.factory(lambda p: object())(list(a))
    other = object()
    assert second.take(a, lambda p: other) is other
    assert first.take(b, lambda p: other) is other
    assert first.take(a, lambda p: other) is original


def test_expanded_harmonic_corpus():
    from music21.chord import Chord
    # All bass-relative compact triads and tetrads, including chromatic clusters.
    configurations = [(48, *(48+x for x in offsets))
                      for n in (2, 3) for offsets in combinations(range(1, 12), n)]
    # Transposed examples, extended chords and dyads.
    configurations += [(bass, bass+4, bass+7) for bass in range(49, 60)]
    configurations += [(bass, bass+3, bass+7) for bass in range(49, 60)]
    configurations += [(48, 49, 50, 54, 58), (48, 52, 55, 58, 59), (48, 55), (48, 54)]
    vs = [vertical(p, i) for i, p in enumerate(configurations)]
    windows = [(v.start_tick, v.end_tick) for v in vs]
    original = harmony.classify_verticals(vs)
    cache = ChordReuse()
    revised = harmony.classify_verticals(vs, chord_cache=cache)
    assert revised == original
    assert original.classified_observations == len(configurations)-2
    expected = consonance_profiles(original, windows, 120)
    actual = consonance_profiles(revised, windows, 120, chord_cache=cache)
    for pitches, a, b in zip(configurations, expected, actual):
        assert a == b, pitches
        assert a['unknown_share'] == 0, pitches
    assert not cache._chords


def test_optional_library_absence(monkeypatch):
    def unavailable():
        raise ImportError('deliberately unavailable')
    monkeypatch.setattr(harmony, '_load_library', unavailable)
    real_import = builtins.__import__
    def guarded(name, *args, **kwargs):
        if name == 'music21.chord':
            raise ImportError('deliberately unavailable')
        return real_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', guarded)
    vs = [vertical((48, 52, 55))]
    cache = ChordReuse()
    a = harmony.classify_verticals(vs)
    b = harmony.classify_verticals(vs, chord_cache=cache)
    assert a == b
    assert b.observations[0].status == harmony.HarmonyStatus.LIBRARY_UNAVAILABLE
    expected = consonance_profiles(a, [(0,120)], 120)
    actual = consonance_profiles(b, [(0,120)], 120, chord_cache=cache)
    assert actual == expected
    assert actual[0]['unknown_share'] == 1
    assert not cache._chords
