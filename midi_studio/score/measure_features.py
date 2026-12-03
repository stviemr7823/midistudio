"""Chronological measure features from existing Score evidence."""
from dataclasses import asdict
from fractions import Fraction as F
from collections import Counter
from bisect import bisect_right
from midi_studio.score.rhythmic_assessment import measure_rows
def overlap(starts,ends,x,y):
    i=max(0,bisect_right(starts,x)-1)
    while i<len(starts) and starts[i]<y:
        d=min(y,ends[i])-max(x,starts[i])
        if d>0: yield i,d
        i+=1
def build_feature_records(m, g, runs, seq, tempos, windows=(), *, ppqn):
    """Integrate record inputs. Unsupported grouped meters require a later fallback."""
    if ppqn <= 0: raise ValueError('Positive PPQN required')
    if g['unsupported_measures']: raise ValueError('Unsupported grouped meter: feature integration requires complete grouped evidence')
    if not m: return {'summary': {'measures': 0}, 'rows': [], 'tonal_windows': list(windows)}
    st=[F(x['start_tick']) for x in m]; en=[F(x['end_tick']) for x in m]
    assert all(x==y for x,y in zip(en,st[1:])) and all(x<y for x,y in zip(st,en))
    def idx(t):
        t=F(t); assert st[0]<=t<en[-1]; return bisect_right(st,t)-1
    rh=measure_rows(g); assert len(rh)==len(m)
    rows=[{'measure':x,'rhythm':y['features'],'rhythm_attacks':y['attacks'],'rhythm_assessment_eligible':not y['partial'] and y['attacks']>0,'channels':{},'pitch_class_ticks':[F(0)]*12,'silent_ticks':F(0),'run_starts':0,'run_refs':[],'melodic_attacks':0,'melodic_intervals':Counter(),'melodic_note_refs':[],'tempo_segments':[],'tonal_window_refs':[]} for x,y in zip(m,rh)]
    assert all(x['bar_1']==y['bar'] for x,y in zip(m,rh))
    for r in g['rows']:
        c=g['cells'][r['cell']]; i=c['bar_1']-1; ch=r['channel']; z=rows[i]['channels'].setdefault(ch,{'attacks':0,'note_ticks':F(0),'velocity_sum':0,'onset_note_indices':[]})
        z['attacks']+=r['onsets']; z['note_ticks']+=F(r['note_ticks']); z['velocity_sum']+=r['velocity_sum']; z['onset_note_indices']+=r['onset_note_indices']
    assert sum(z['attacks'] for r in rows for z in r['channels'].values())==g['accepted']
    assert sum(z['note_ticks'] for r in rows for z in r['channels'].values())==F(g['accounted_note_ticks'])
    covered=[F(0)]*len(m)
    for r in runs:
        x,y=F(r['start_tick']),F(r['end_tick']); rows[idx(x)]['run_starts']+=1
        for i,d in overlap(st,en,x,y):
            z=rows[i]; covered[i]+=d; z['run_refs'].append(r['run_index'])
            if not r['pitch_classes']: z['silent_ticks']+=d
            for pc in r['pitch_classes']: z['pitch_class_ticks'][pc]+=d
    assert covered==[y-x for x,y in zip(st,en)]
    for s in seq:
        prev=None
        for e in s['events']:
            z=rows[idx(e['start_tick'])]; z['melodic_attacks']+=1; z['melodic_note_refs'].append(e['source_index'])
            if prev is not None: z['melodic_intervals'][e['pitch']-prev['pitch']]+=1
            prev=e
    assert len({v for r in rows for v in r['melodic_note_refs']})==sum(r['melodic_attacks'] for r in rows)
    assert F(tempos[0]['tick'])==st[0]
    for j,t in enumerate(tempos):
        x=F(t['tick']); y=F(tempos[j+1]['tick']) if j+1<len(tempos) else en[-1]
        for i,d in overlap(st,en,x,y): rows[i]['tempo_segments'].append({'index':j,'ticks':d,'tempo_us':t['tempo_us']})
    assert all(sum(t['ticks'] for t in r['tempo_segments'])==en[i]-st[i] for i,r in enumerate(rows))
    for w in windows:
        for i in range(w['start_bar_1']-1,w['end_bar_1']): rows[i]['tonal_window_refs'].append(w['window_index'])
    for i,r in enumerate(rows):
        dur=en[i]-st[i]; pitched=[(ch,z) for ch,z in r['channels'].items() if ch!=9]; sounding=[ch for ch,z in pitched if z['note_ticks']>0]
        r['derived']={'pitched_sounding_channels':sounding,'pitched_attack_channels':[ch for ch,z in pitched if z['attacks']>0],'pitched_attacks_per_quarter':float(sum(z['attacks'] for ch,z in pitched)*ppqn/dur),'collection_starts_per_quarter':float(r['run_starts']*ppqn/dur),'mean_pitched_polyphony':float(sum(z['note_ticks'] for ch,z in pitched)/dur),'monophonic_attack_coverage':r['melodic_attacks']/sum(z['attacks'] for ch,z in pitched) if sum(z['attacks'] for ch,z in pitched) else None,'pitch_class_time_share':[float(v/dur) for v in r['pitch_class_ticks']],'tempo_us_mean':float(sum(t['ticks']*t['tempo_us'] for t in r['tempo_segments'])/dur)}
        assert 0<=r['silent_ticks']<=dur and all(0<=v<=dur for v in r['pitch_class_ticks'])
    summary={'measures':len(rows),'source_attacks':g['accepted'],'monophonic_attacks':sum(r['melodic_attacks'] for r in rows),'intervals':sum(sum(r['melodic_intervals'].values()) for r in rows),'measures_without_melodic_attacks':sum(not r['melodic_attacks'] for r in rows),'measures_without_pitched_activity':sum(not r['derived']['pitched_sounding_channels'] for r in rows),'tempo_segments':sum(len(r['tempo_segments']) for r in rows),'measures_with_multiple_tempos':sum(len(r['tempo_segments'])>1 for r in rows),'run_starts':sum(r['run_starts'] for r in rows),'max_sounding_channels':max(len(r['derived']['pitched_sounding_channels']) for r in rows),'tonal_windows':len(windows)}
    return {'summary':summary,'rows':rows,'tonal_windows':list(windows)}

def analyze_measure_features(mapping, grouped, continuity, monophonic, tempos, tonal_windows=()):
    """Integrate existing native analytical objects without repeating analysis."""
    m=[dict(bar_1=i+1, **asdict(x)) for i,x in enumerate(mapping.measures)]
    runs=[dict(run_index=i, **asdict(x)) for i,x in enumerate(continuity.runs)]
    seq=[asdict(x) for x in monophonic.sequences]
    windows=[dict(window_index=i, **asdict(x)) for i,x in enumerate(tonal_windows)]
    return build_feature_records(m,grouped,runs,seq,[asdict(x) for x in tempos],windows,ppqn=mapping.ticks_per_beat)
