"""Bounded expressive evidence from native MIDI attacks and tempo chronology."""
from fractions import Fraction
from dataclasses import asdict
from bisect import bisect_right
import math
from collections import Counter

def trends(points, *, minimum_changes, minimum_span, threshold, relative=False):
    """Points are (coordinate, value); split on reversal, large jumps or gaps upstream."""
    candidates = []
    for direction in (1, -1):
        run = []
        def finish():
            if len(run) < minimum_changes + 1:
                return
            a, b = run[0], run[-1]
            delta = direction * (b[1] - a[1])
            required = threshold * a[1] if relative else threshold
            steps = [direction * (q[1]-p[1]) for p,q in zip(run,run[1:])]
            if (b[0]-a[0] >= minimum_span and delta >= required
                    and sum(s > 0 for s in steps) >= minimum_changes
                    and delta >= .8 * sum(abs(s) for s in steps)):
                candidates.append(dict(direction='rising' if direction == 1 else 'falling',
                    start=a[0], end=b[0], initial=a[1], final=b[1], changes=sum(s>0 for s in steps)))
        for point in points:
            if run:
                step = point[1]-run[-1][1]
                tolerance = .02*run[-1][1] if relative else 2
                abrupt = abs(step)/run[-1][1] >= .15 if relative else abs(step)>=12
                gap = point[0]-run[-1][0] > 4 if relative else point[0]-run[-1][0] != 1
                if abrupt or gap or direction*step < -tolerance:
                    previous = run[-1]
                    finish()
                    run = [] if abrupt or gap else [previous]
            run.append(point)
        finish()
    return sorted(candidates, key=lambda x:(x['start'],x['end'],x['direction']))


def tempo_candidates(tempo_map, measures, ppqn):
    if not measures or not tempo_map:
        return {'trends':[], 'abrupt':[]}
    if ppqn <= 0:
        raise ValueError('Invalid PPQN')
    start,end = (Fraction(measures[0]['start_tick']), Fraction(measures[-1]['end_tick']))
    points = {}
    for row in tempo_map:
        bpm=float(row['bpm'])
        if not math.isfinite(bpm) or bpm<=0:
            raise ValueError('Invalid tempo')
        points[Fraction(row['tick'])]=bpm
    prior=[t for t in points if t<=start]
    if not prior:
        return {'trends':[], 'abrupt':[]}
    effective=[(start,points[max(prior)])]+[(t,points[t]) for t in sorted(points) if start<t<end]
    compact=[]
    for t,v in effective:
        if not compact or v!=compact[-1][1]:
            compact.append((float((t-start)/ppqn),v))
    abrupt=[dict(at=b[0],initial=a[1],final=b[1]) for a,b in zip(compact,compact[1:]) if abs(b[1]-a[1])/a[1]>=.15]
    return {'trends':trends(compact,minimum_changes=3,minimum_span=4,threshold=.10,relative=True), 'abrupt':abrupt}


def dynamics_candidates(rows):
    channels={}
    for row in rows:
        bar=int(row['measure']['bar_1'])
        for ch,z in row['channels'].items():
            ch=int(ch)
            if ch==9 or z['attacks']<2:
                continue
            channels.setdefault(ch,[]).append((bar,z['velocity_sum']/z['attacks']))
    result={}
    for ch,points in sorted(channels.items()):
        contrasts=[]
        for i in range(len(points)-3):
            a,b,c,d=points[i:i+4]
            if d[0]-a[0]!=3: continue
            low=(a[1]+b[1])/2; high=(c[1]+d[1])/2
            if abs(high-low)>=12 and abs(a[1]-b[1])<=5 and abs(c[1]-d[1])<=5:
                contrasts.append(dict(start=a[0],end=d[0],initial=low,final=high))
        result[ch]={'trends':trends(points,minimum_changes=3,minimum_span=3,threshold=12), 'contrasts':contrasts}
    return result


def group(events):
    groups=[]
    for e in sorted(events,key=lambda x:x['at']):
        if not groups or e['at']-groups[-1][-1]['at']>4 or abs(e['initial']-groups[-1][-1]['final'])>1 or e['at']-groups[-1][0]['at']>16:
            groups.append([])
        groups[-1].append(e)
    out=[]
    for g in groups:
        rates=[g[0]['initial']]+[e['final'] for e in g]
        out.append(dict(start=g[0]['at'],end=g[-1]['at'],start_bar=g[0]['bar'],end_bar=g[-1]['bar'],initial=rates[0],final=rates[-1],minimum=min(rates),maximum=max(rates),event_count=len(g),returned_near_initial=len(g)>1 and abs(rates[-1]/rates[0]-1)<=.05,score=(max(rates)-min(rates))/rates[0],events=g))
    return out

def overlap(a,b):
    return max(0,min(a['end'],b['end'])-max(a['start'],b['start'])+1)/min(a['end']-a['start']+1,b['end']-b['start']+1)

def select(rows,limit,prior=()):
    picked=[]; remaining=list(rows); suppressed=0
    while remaining and len(picked)<limit:
        eligible=[]
        for r in remaining:
            if any(r['channel']==s['channel'] and overlap(r,s)>=.5 for s in [*prior,*picked]):
                suppressed+=1
            else: eligible.append(r)
        remaining=eligible
        if not remaining: break
        # Prefer channel variety without imposing a hard per-channel cap.
        r=max(remaining,key=lambda x:(x['score']/(1+sum(s['channel']==x['channel'] for s in picked)*.5),-x['start'],-int(x['channel'])))
        picked.append(r); remaining.remove(r)
    return sorted(picked,key=lambda x:(x['start'],int(x['channel']))),suppressed

def consolidate(d):
    t=d['tempo']; groups=group(t['abrupt']); trends=[]; contrasts=[]
    for ch, kinds in d['dynamics'].items():
        for kind,target in [('trends',trends),('contrasts',contrasts)]:
            for r in kinds[kind]:
                density=[p['attacks_per_quarter'] for p in r['profile']]
                target.append(dict(r,channel=ch,program_zero_based=d['channels'][ch]['program_zero_based'],score=abs(r['final']-r['initial']),density_min=min(density),density_max=max(density),density_ratio=max(density)/min(density),attacks=sum(p['attacks'] for p in r['profile'])))
    a,sa=select(trends,6); b,sb=select(contrasts,4,a)
    gt=sorted(sorted(t['trends'],key=lambda x:-abs(x['final']/x['initial']-1))[:4],key=lambda x:x['start'])
    gp=sorted(sorted(groups,key=lambda x:-x['score'])[:4],key=lambda x:x['start'])
    assert sum(g['event_count'] for g in groups)==len(t['abrupt'])
    assert len(trends)==d['counts']['dynamic_trends'] and len(contrasts)==d['counts']['dynamic_contrasts']
    assert all(not (x['channel']==y['channel'] and overlap(x,y)>=.5) for x in a for y in b)
    return dict(file=d['file'],counts=d['counts'],extraction_error_count=d['extraction_error_count'],abrupt_group_count=len(groups),overlap_suppressed_encountered=sa+sb,tempo_trends=gt,abrupt_passages=gp,dynamic_trends=a,dynamic_contrasts=b)


def compact_selection(data):
    selected = consolidate(data)
    selected.pop('file')
    for key in ('tempo_trends', 'abrupt_passages', 'dynamic_trends', 'dynamic_contrasts'):
        for row in selected[key]:
            for field in ('profile', 'events', 'score'):
                row.pop(field, None)
            if 'channel' in row:
                row['channel'] = int(row['channel'])
    return selected


def expressive_characteristics(source):
    measures = [asdict(m) for m in source.measure_map.measures]
    starts = [Fraction(m['start_tick']) for m in measures]
    ends = [Fraction(m['end_tick']) for m in measures]
    ppqn = source.ticks_per_beat
    def bar_at(tick):
        i = bisect_right(starts, tick)-1
        if not 0 <= i < len(starts) or tick >= ends[i]:
            raise ValueError('Expressive evidence attack outside measure map')
        return i+1
    rows = [{'measure':{'bar_1':i+1},'channels':{}} for i in range(len(measures))]
    for note in source.notes:
        bar = bar_at(int(note['start_tick']))
        ch = int(note['channel'])
        z = rows[bar-1]['channels'].setdefault(ch, {'attacks':0,'velocity_sum':0})
        z['attacks'] += 1
        z['velocity_sum'] += int(note['velocity'])
    tempo = tempo_candidates([asdict(t) for t in source.tempo_map], measures, ppqn)
    dynamics = dynamics_candidates(rows)
    def tempo_bar(q):
        return bar_at(starts[0]+round(q*ppqn))
    for row in tempo['trends']:
        row.update(start_bar=tempo_bar(row['start']),end_bar=tempo_bar(row['end']))
    for row in tempo['abrupt']:
        row['bar'] = tempo_bar(row['at'])
    channels = {}
    for ch, kinds in dynamics.items():
        channels[ch] = {'program_zero_based':source.channel_programs.get(ch)}
        for row in kinds['trends']+kinds['contrasts']:
            profile = []
            for bar in range(row['start'], row['end']+1):
                z = rows[bar-1]['channels'][ch]
                profile.append({'bar':bar,'attacks':z['attacks'],
                    'mean_velocity':z['velocity_sum']/z['attacks'],
                    'attacks_per_quarter':float(z['attacks']*ppqn/(ends[bar-1]-starts[bar-1]))})
            row['profile'] = profile
    counts = {'tempo_trends':len(tempo['trends']), 'abrupt':len(tempo['abrupt']),
        'dynamic_trends':sum(len(d['trends']) for d in dynamics.values()),
        'dynamic_contrasts':sum(len(d['contrasts']) for d in dynamics.values())}
    result = compact_selection(dict(file='',counts=counts,tempo=tempo,dynamics=dynamics,
        channels=channels,extraction_error_count=len(source.errors)))
    result['extraction_error_types'] = dict(sorted(Counter(e.split(':',1)[0] for e in source.errors).items()))
    return result
