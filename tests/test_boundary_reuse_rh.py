"""Regression witnesses for bounded structural profile reuse."""
from copy import deepcopy
from unittest.mock import patch
from midi_studio.score import structural_boundaries as b


def rows(n=12, partial=()):
    return [dict(measure=dict(bar_1=i+1,start_tick=str(i*480),end_tick=str((i+1)*480),numerator=4,denominator=4,partial=i in partial),channels={'0':dict(note_ticks=str(100+i))},pitch_class_ticks=[str((k+i)%12) for k in range(12)],melodic_intervals={'2':i+4},rhythm=None,rhythm_assessment_eligible=False,derived=dict(pitched_attacks_per_quarter=i+1,mean_pitched_polyphony=2,collection_starts_per_quarter=1,monophonic_attack_coverage=None,tempo_us_mean=500000),silent_ticks='0') for i in range(n)]


def uncached(data, **kwargs):
    # Force each profile request to miss by giving every call a fresh
    # reference calculation in the original loop, independently of reuse.
    # The oracle below computes every eligible left/right distance directly.
    result={}
    for w in kwargs['scales']:
        records=[]
        for i in range(w,len(data)-w+1):
            left,right=data[i-w:i],data[i:i+w]
            if any(r['measure']['partial'] for r in left+right):
                continue
            a,c=b.profile(left),b.profile(right)
            parts,scores=b.distances(a,c)
            records.append((data[i]['measure']['bar_1'],parts,scores,b.relative(a['tempo'],c['tempo']),[a['interval_count'],c['interval_count']],[a['rhythm_eligible'],c['rhythm_eligible']]))
        result[str(w)]=records
    return result


def assert_exact(data, scales):
    original=deepcopy(data)
    expected=uncached(data,scales=scales)
    actual=b.analyze_boundaries(data,scales=scales)
    for scale, group in actual.items():
        records=[(r['bar_1'],r['components'],r['distances'],r['tempo_relative'],r['melodic_interval_counts'],r['rhythm_eligible_counts']) for r in group['records']]
        assert records==expected[scale]
    assert data==original
    return actual


def test_profile_reuse_count():
    data=rows()
    with patch.object(b,'profile',wraps=b.profile) as profile:
        actual=b.analyze_boundaries(data,scales=(2,))
        assert len(actual['2']['records'])==9
        assert profile.call_count==11
    assert_exact(data,(2,))


def test_partial_measure_gaps():
    assert_exact(rows(18,(3,8,9,15)),(1,2,4))


def test_independent_scales():
    data=rows(24)
    together=assert_exact(data,(2,4,8))
    for scale in (2,4,8):
        assert together[str(scale)]==b.analyze_boundaries(data,scales=(scale,))[str(scale)]


def test_exact_boundary_evidence():
    data=rows(18)
    data[6]['measure']['numerator']=3
    data[6]['derived']['tempo_us_mean']=600000
    actual=assert_exact(data,(1,2,4))
    inventory=b.boundary_inventory(actual)
    assert any(r['meter_transition'] for r in inventory)
    assert actual==b.analyze_boundaries(deepcopy(data),scales=(1,2,4))


def test_short_and_independent_inputs():
    assert_exact([], (1,2,4))
    assert_exact(rows(1),(1,2,4))
    first=rows(12)
    prior=b.analyze_boundaries(first,scales=(2,))
    second=rows(12)
    second[4]['derived']['mean_pitched_polyphony']=99
    assert assert_exact(second,(2,))!=prior
    assert b.analyze_boundaries(first,scales=(2,))==prior
