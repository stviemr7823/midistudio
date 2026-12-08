import mido
from midi_studio.midi.inspection.session import MidiInspection
from midi_studio.inquiry.references import MusicalReferences, extract_motive
from test_inquiry_broker import broker


def inspection():
    mid=mido.MidiFile(ticks_per_beat=480)
    track=mid.add_track()
    track.append(mido.Message('program_change',channel=0,program=48))
    track.append(mido.Message('note_on',channel=0,note=60,velocity=80))
    track.append(mido.Message('note_off',channel=0,note=60,time=100))
    track.append(mido.Message('program_change',channel=0,program=56,time=20))
    track.append(mido.Message('note_on',channel=0,note=64,velocity=80))
    track.append(mido.Message('note_off',channel=0,note=64,time=100))
    return MidiInspection.from_midi(mid)


def test_program_change_scope():
    r=MusicalReferences(broker([(0,60,0,100),(0,64,120,100)]),inspection())
    result=r.harmony_for_instrument(1,1,family='strings')
    assert result['total_attacks']==1 and result['voicings'][0]['pitches']==[60]
    assert result['complete'] and result['instruments'][0]['program']==48
    assert r.harmony_for_instrument(1,1,instrument='Trumpet')['voicings'][0]['pitches']==[64]


def test_missing_attribution():
    r=MusicalReferences(broker([(0,61,0,100)]),inspection())
    result=r.harmony_for_instrument(1,1,family='strings')
    assert result['status']=='no_attributed_notes' and result['ambiguous_notes']==1


def test_extract():
    b=broker([(0,p,t,d) for p,t,d in [(67,0,100),(67,120,100),(67,240,100),(63,360,480),(65,960,100)]])
    r=extract_motive(b,1,1,[1],limit=1)
    assert r['candidate_count']==2 and r['truncated']
    assert r['candidates'][0]['durations']==[100,100,100,480]
    assert r['candidates'][0]['onset_gaps']==[120,120,120]


def test_polyphonic_reference():
    b=broker([(0,60,0,100),(0,64,0,100),(0,62,120,100),(0,63,240,100)])
    r=extract_motive(b,1,1,[1],length=3)
    assert r['candidate_count']==0 and r['ambiguous_windows_skipped']==1
