"""Bounded accompaniment-pattern evidence; not inferred musical roles."""
from collections import defaultdict
from statistics import median
from bisect import bisect_left

def grouped_attacks(notes, tolerance):
    # Anchor each group at its first attack; never chain adjacent attacks.
    groups=[]
    for t,p,d,k in sorted(notes):
        if not groups or t-groups[-1][0]>tolerance:
            groups.append((t,set()))
        groups[-1][1].add(p)
    return [(t,tuple(sorted(p))) for t,p in groups]


def cell_kind(cell,kind):
    singles=all(len(p)==1 for p in cell)
    q=[p[0] for p in cell] if singles else []
    triad=singles and len(set(q))==3 and any({(v-r)%12 for v in q} in ({0,4,7},{0,3,7},{0,3,6},{0,4,8}) for r in q)
    if kind=='Alberti bass': return triad and q[0]<q[2]<q[1] and q[1]==q[3]
    if kind=='broken triad': return triad and len(q)==3
    if kind=='repeated chords': return len(cell[0])>=2 and cell[0]==cell[1]
    if kind=='alternating bass and chord': return len(cell[0])==1 and len(cell[1])>=2 and cell[0][0]<min(cell[1])
    return singles and len(set(q))>=2 and not (len(q)==4 and q[:2]==q[2:])


def shape(cell,kind):
    # For broken triads preserve the order of the three chord tones.
    # Other named patterns have their ordering built into cell_kind.
    if kind=='broken triad':
        q=[p[0] for p in cell]; return tuple(sorted(q).index(v) for v in q)
    return None


def tolerant_patterns(events):
    found=[]; n=len(events)
    for kind,width in [('Alberti bass',4),('broken triad',3),('repeated chords',2),('alternating bass and chord',2),('ostinato',4),('ostinato',3)]:
        i=0
        while i+2*width<=n:
            first=[p for t,p in events[i:i+width]]
            if not cell_kind(first,kind): i+=1; continue
            gaps=[events[k+1][0]-events[k][0] for k in range(i,i+2*width-1)]
            spacing=median(gaps)
            if spacing<=0 or any(abs(g-spacing)>max(1,spacing*.20) for g in gaps): i+=1; continue
            j=i+width; examples=[first]; changed=0
            while j+width<=n:
                cell=[p for t,p in events[j:j+width]]
                if not cell_kind(cell,kind) or shape(cell,kind)!=shape(first,kind): break
                if kind=='ostinato' and cell!=first: break
                if any(abs(events[k+1][0]-events[k][0]-spacing)>max(1,spacing*.20) for k in range(j-1,j+width-1)): break
                if cell!=first: changed+=1
                if cell not in examples and len(examples)<4: examples.append(cell)
                j+=width
            if j-i<2*width: i+=1; continue
            found.append(dict(kind=kind,start_tick=events[i][0],last_attack_tick=events[j-1][0],cell=[list(x) for x in first],example_cells=examples,changed_cycles=changed,cycles=(j-i)//width,spacing_ticks=spacing,attacks=j-i))
            i=j
    return found


def accompaniment_patterns(source, measure_at):
    channels=defaultdict(list)
    for k,n in enumerate(source.notes):
        if int(n['channel'])!=9 and int(n['duration_ticks'])>0:
            channels[int(n['channel'])].append((int(n['start_tick']),int(n['pitch']),int(n['duration_ticks']),k))
    tolerance=max(0,round(source.ticks_per_beat/32))
    results=[]
    for ch,notes in channels.items():
        events=grouped_attacks(notes,tolerance)
        views={'all attacks':events,'lowest attack':[(t,(p[0],)) for t,p in events],'highest attack':[(t,(p[-1],)) for t,p in events]}
        seen=set()
        for view,ev in views.items():
            for row in tolerant_patterns(ev):
                key=(row['kind'],row['start_tick'],row['last_attack_tick'],str(row['cell']))
                if key in seen: continue
                seen.add(key); results.append(dict(row,channel=ch,view=view))
        events_exact = grouped_attacks(notes, 0)
        times=[t for t,p in events_exact]; highs=[max(p) for t,p in events_exact]
        for t,p,d,k in notes:
            if d<2*source.ticks_per_beat: continue
            a,b=bisect_left(times,t),bisect_left(times,t+d)
            # Bound work for very long pedal tones; only need two higher attacks.
            count=0
            for h in highs[a:b]:
                if h>p: count+=1
                if count==2: break
            if count==2: results.append(dict(kind='sustained lower note',channel=ch,view='same-channel overlap',start_tick=t,end_tick=t+d,pitch=p,source_index=k,attacks=2))
    counts=defaultdict(int); selected=[]
    for r in sorted(results,key=lambda r:(r['kind'],-r['attacks'],r['start_tick'],r['channel'])):
        counts[r['kind']]+=1
        if counts[r['kind']]<=2: selected.append(r)
    selected.sort(key=lambda r: r['kind']=='sustained lower note')
    for row in selected:
        row['start_measure'] = measure_at(row['start_tick'])
        row['end_measure'] = measure_at(row['last_attack_tick'] if 'last_attack_tick' in row else row['end_tick']-1)
    return dict(counts=dict(counts), examples=selected, channels=len(channels), grouping_ticks=tolerance)
