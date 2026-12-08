from test_inquiry_broker import broker
from midi_studio.inquiry.references import extract_motive
from midi_studio.inquiry.recurrence import qualify_recurrence


def run(rows, length=4, **options):
    b=broker(rows)
    r=extract_motive(b,1,1,[1],length=length)
    ref=dict(r['candidates'][0],snapshot=r['snapshot'])
    return qualify_recurrence(b,ref,1,2,[1,2,3],tolerance_percent=0,**options)


def figure(ch, start, pitches, durations=(90,90,90,400)):
    return [(ch,p,start+i*120,d) for i,(p,d) in enumerate(zip(pitches,durations))]


def test_octave_doubling():
    rows=figure(0,0,[67,67,67,63])+figure(1,0,[55,55,55,51])+figure(2,0,[65,65,65,61])
    r=run(rows)
    assert (r['raw_occurrences'],r['independent_occurrences'],r['collective_statements'])==(3,3,2)
    assert r['collective_recurrences_excluding_reference']==1


def test_near_synchronous_separate():
    r=run(figure(0,0,[67,67,67,63])+figure(1,1,[55,55,55,51]))
    assert r['collective_statements']==2


def test_overlap():
    r=run([(0,60,i*120,90) for i in range(7)],length=3)
    assert (r['raw_occurrences'],r['independent_occurrences'],r['overlapping_windows_removed'])==(5,2,3)


def test_counts_beyond_examples():
    rows=[(0,60,i*20,10) for i in range(60)]+[(1,48,i*20,10) for i in range(60)]
    r=run(rows,length=3)
    assert r['independent_occurrences']==40 and r['collective_statements']==20
    assert len(r['collective_examples'])==12 and r['collective_examples_truncated']
