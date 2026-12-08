import pytest
from test_inquiry_broker import broker
from midi_studio.inquiry.references import extract_motive
from midi_studio.inquiry.motives import search_reference


def fixture():
    rows=[]
    for start, pitches, durations, gap in [(0,[67,67,67,63],[90,90,90,400],120),(800,[65,65,65,61],[90,90,90,400],120),(1600,[67,67,67,63],[90]*4,120),(2200,[70,70,70,66],[180,180,180,800],240),(3200,[60,61,62,63],[90,90,90,400],120)]:
        rows.extend((0,p,start+i*gap,durations[i]) for i,p in enumerate(pitches))
    b=broker(rows)
    r=extract_motive(b,1,1,[1]); return b,dict(r['candidates'][0],snapshot=r['snapshot'])

@pytest.mark.parametrize('mode,count',[('exact',1),('transposed',2),('rhythmic',3)])
def test_modes(mode,count):
    b,r=fixture(); result=search_reference(b,r,1,2,[1],mode=mode,tolerance_percent=0)
    assert result['count']==count and result['recurrences_excluding_reference']==count-1


def test_proportional():
    b,r=fixture(); result=search_reference(b,r,1,2,[1],proportional=True,tolerance_percent=0)
    assert result['count']==3 and '2' in [e['scale'] for e in result['examples']]


def test_reference_validation():
    b,r=fixture()
    for change in (dict(snapshot='wrong'),dict(durations=[90]*4),dict(tick=1)):
        with pytest.raises(ValueError): search_reference(b,dict(r,**change),1,2,[1])


def test_scope():
    b,r=fixture(); result=search_reference(b,r,2,2,[1],proportional=True,tolerance_percent=0)
    assert result['count']==1 and not result['original_included']


def test_tolerance_and_ambiguity():
    rows=[(0,p,t,d) for p,t,d in [(67,0,90),(67,120,90),(67,240,90),(63,360,400),(65,900,99),(65,1020,99),(65,1140,99),(61,1260,440),(65,1800,90),(65,1920,90),(65,2040,90),(61,2160,400),(60,1920,90)]]
    b=broker(rows); r=extract_motive(b,1,1,[1]); ref=dict(r['candidates'][0],snapshot=r['snapshot'])
    assert search_reference(b,ref,1,2,[1],tolerance_percent=9)['count']==1
    result=search_reference(b,ref,1,2,[1],tolerance_percent=10)
    assert result['count']==2 and result['ambiguous_windows_skipped']>=1
