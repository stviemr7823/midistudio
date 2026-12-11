"""Regression witnesses for analysis-local repetition encoding reuse."""
from fractions import Fraction
from types import SimpleNamespace
from unittest.mock import patch
from midi_studio.score import repetition as r
from midi_studio.score.sequences import SequenceEvent, MusicalSequence, SequenceKind


def event(i, pcs, bass):
    return SequenceEvent(Fraction(i*5,2), Fraction(i*5,2)+1, i,
                         pitch=60, pitch_classes=pcs, bass_class=bass)


def test_cached_and_uncached_signatures():
    events=tuple(event(i, pcs, bass) for i,(pcs,bass) in enumerate(
        [((0,4,7),0), ((1,5,8),5), ((),None), ((0,4,7),7)]*3))
    for rep in r.Representation:
        cache={}
        for i in range(9):
            window=events[i:i+4]
            assert r.signature(rep,window,_encoding_cache=cache)==r.signature(rep,window)


def test_symmetric_canonical_shifts():
    result=r.signature(r.Representation.RELATIVE_VERTICAL_COLLECTION,
                       (event(0,(0,4,8),0),))
    assert result[0]==((0,4,8),)
    assert result[2]==(0,4,8)


def test_silence_and_empty_collections():
    rep=r.Representation.RELATIVE_COLLECTION_RUN
    assert r.signature(rep,())[0]==()
    result=r.signature(rep,(event(0,(),None),event(1,(),None)))
    assert result[0]==(((),None),((),None))
    assert result[2]==tuple(range(12))
    assert result[4] is True


def test_bass_preservation():
    rep=r.Representation.COLLECTION_RUN
    result=r.signature(rep,(event(0,(0,4,7),0),event(1,(0,4,7),4)))
    assert result[0]==(((0,4,7),0),((0,4,7),4))
    assert not result[4]


def test_index_cache_isolation():
    events=tuple(event(i,(0,4,7),0) for i in range(8))
    seq=MusicalSequence('witness',SequenceKind.MONOPHONIC,0,events)
    analysis=SimpleNamespace(monophonic=SimpleNamespace(sequences=(seq,)),vertical=seq,collection_runs=seq)
    with patch.object(r,'_collection_encodings',wraps=r._collection_encodings) as encode:
        a=r.index_repetition(analysis,r.Representation.RELATIVE_COLLECTION_RUN,3)
        assert encode.call_count==1
        b=r.index_repetition(analysis,r.Representation.RELATIVE_COLLECTION_RUN,3)
        assert encode.call_count==2
        assert a==b
