import numpy as np
import pytest
from midi_studio.midi.models import NOTE_DTYPE
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.inquiry.broker import EvidenceBroker


def broker(rows):
    notes=np.zeros(len(rows),dtype=NOTE_DTYPE)
    for i,row in enumerate(rows):
        for k,v in zip(('channel','pitch','start_tick','duration_ticks'),row): notes[i][k]=v
    return EvidenceBroker(notes,build_measure_map(480,3840))


def test_repeated_chord():
    b=broker([(0,p,t,100) for t in (0,240,480) for p in (60,64,67)]+[(1,72,0,900)])
    r=b.harmony(1,1,[1]); assert r['total_attacks']==3; assert r['voicings'][0]['pitches']==[60,64,67]; assert r['voicings'][0]['count']==3


def test_sustain_across_bar():
    b=broker([(0,60,1800,300)])
    assert b.harmony(2,2,[1])['total_attacks']==0


def test_motive_modes():
    b=broker([(0,p,t,50) for t,p in zip((0,120,240,360,720,840,960,1080),(67,67,67,63,65,65,65,61))])
    for mode,n in [('exact',1),('transposed',2),('rhythmic',2)]:
        assert b.search_motive(1,2,[1],[67,67,67,63],[120]*3,mode)['count']==n


def test_polyphony_and_scope():
    b=broker([(0,60,0,100),(0,64,0,100),(0,60,120,100),(0,60,240,100)])
    r=b.search_motive(1,1,[1],[60]*3,[120]*2); assert r['count']==0 and r['ambiguous_windows_skipped']==1
    with pytest.raises(ValueError): b.harmony(0,1,[1])
    with pytest.raises(ValueError): b.harmony(1,1,[10])


def test_identity_and_read_only():
    b=broker([(0,60,0,100)]); assert b.overview()['snapshot']==b.harmony(1,1,[1])['snapshot']
    with pytest.raises(ValueError): b.notes[0]['pitch']=70

