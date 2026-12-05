"""Bounded motivic and continuing-line evidence, using accepted MT03 witnesses."""
from collections import Counter, defaultdict
from statistics import median
from midi_studio.score.repetition import Representation, index_repetition, independent_occurrences

LENGTHS=(3,4)
REPS=(Representation.RELATIVE_MELODIC_COMBINED,Representation.RELATIVE_MELODIC_PROPORTIONAL_ONSETS)
CAP=6
MIN_NOTES=8

def split(events,tpb):
    run=[]
    for e in events:
        if run and 2*(e.start_tick-run[-1].end_tick)>=tpb:
            yield run
            run=[]
        run.append(e)
    if run: yield run

def describe(events,tpb):
    pitches=[e.pitch for e in events]
    steps=[b-a for a,b in zip(pitches,pitches[1:])]
    signs=[(d>0)-(d<0) for d in steps if d]
    turns=sum(a!=b for a,b in zip(signs,signs[1:]))
    contour=('level' if not signs else 'ascending' if all(s>0 for s in signs) else 'descending' if all(s<0 for s in signs) else ('arch' if signs[0]>0 else 'valley') if turns==1 else 'mixed')
    counts=Counter('repeated' if d==0 else 'stepwise' if abs(d)<=2 else 'leap' for d in steps)
    durations=[e.duration_ticks for e in events]
    span=events[-1].end_tick-events[0].start_tick
    assert all(a.end_tick<=b.start_tick for a,b in zip(events,events[1:]))
    assert sum(counts.values())==len(events)-1
    return dict(notes=len(events),start_tick=int(events[0].start_tick),end_tick=int(events[-1].end_tick),span_quarters=float(span/tpb),sounding_share=float(sum(durations)/span),pitch_min=min(pitches),pitch_max=max(pitches),compass_semitones=max(pitches)-min(pitches),contour=contour,direction_changes=turns,net_interval=pitches[-1]-pitches[0],interval_counts=dict(counts),stepwise_share=counts['stepwise']/len(steps),repeated_share=counts['repeated']/len(steps),leap_share=counts['leap']/len(steps),median_note_quarters=float(median(durations)/tpb),distinct_note_durations=len(set(durations)),examples=[dict(source_index=e.source_index,pitch=e.pitch,start_tick=int(e.start_tick),duration_ticks=int(e.duration_ticks)) for e in events[:16]],example_truncated=len(events)>16)

def qualify(pitches, row):
    # Separate two simple kinds of figuration; leave all other lines provisional.
    # Coverage counts notes in exact local pitch cycles, not overlapping matches.
    n=len(pitches)
    covered=set()
    for period in (2,3,4):
        width=3*period
        for i in range(n-width+1):
            cell=pitches[i:i+period]
            if len(set(cell))>1 and pitches[i:i+width]==cell*3:
                covered.update(range(i,i+width))
    cycle_share=len(covered)/n
    turns=row['direction_changes']
    turn_share=turns/max(1,n-2)
    rapid=row['median_note_quarters']<=0.25
    if rapid and turn_share>=0.85 and row['stepwise_share']>=0.75:
        label='rapid alternating figuration candidate'
    elif cycle_share>=0.60:
        label='repetitive pitch figuration candidate'
    else:
        label='continuing melodic passage candidate'
    return dict(qualification=label,cycle_coverage=cycle_share,direction_change_share=turn_share)


def short_motives(analysis, source_notes, tpb):
    mono=analysis.monophonic
    candidates=[]; stats=[]
    seqs={s.identity:s for s in mono.sequences}
    minimum=3
    for rep in REPS:
        for length in LENGTHS:
            idx=index_repetition(analysis,rep,length)
            count=Counter()
            for g in idx.groups:
                count['groups']+=1
                if g.low_information: count['constant_pitch']+=1; continue
                independent=independent_occurrences(g.occurrences)
                channels={o.channel for o in g.occurrences}
                # Simultaneous cross-channel doubling is not independent recurrence.
                if len(independent)<minimum: count['below_minimum']+=1; continue
                o=g.occurrences[0]
                notes=seqs[o.sequence].events[o.offset:o.offset+length]
                pitches=[e.pitch for e in notes]
                steps=[b.start_tick-a.start_tick for a,b in zip(notes,notes[1:])]
                durations=[e.duration_ticks for e in notes]
                if (len(set(pitches))==2 and all(a!=b for a,b in zip(pitches,pitches[1:]))
                    and len(set(steps))==1 and len(set(durations))==1):
                    count['regular_alternation_deferred']+=1; continue
                count['eligible']+=1
                anchors={o.pitch_anchor for o in g.occurrences}
                scales={o.rhythm_scale for o in g.occurrences}
                flags=[]
                if len(anchors)>1: flags.append('transposition')
                if len(channels)>1: flags.append('cross_channel')
                if len(scales)>1: flags.append('proportional_onset_change')
                if any(a.end_tick==b.start_tick for a,b in zip(independent,independent[1:])): flags.append('adjacent_repeat')
                if independent[-1].start_tick-independent[0].end_tick>=4*tpb: flags.append('separated_return')
                candidates.append((rep,length,g,independent,flags))
            stats.append(dict(representation=rep.value,length=length,positions=idx.positions,**count))
    # Separate budgets for short motifs; rank by independent recurrence.
    selected=[]; seen=set(); quota=Counter()
    def key(c):
        rep,n,g,ind,flags=c
        return (-len(ind), 0 if rep==REPS[0] else 1, str(g.signature))
    def footprint(c):
        return frozenset((o.sequence,o.offset) for o in c[2].occurrences)
    for n in (4,3):
        for c in sorted((c for c in candidates if c[1]==n),key=key):
            if quota[n]>=3: break
            ident=(n,footprint(c))
            if ident in seen: continue
            selected.append(c); seen.add(ident); quota[n]+=1
    def encode(c):
        rep,n,g,ind,flags=c
        seqs={s.identity:s for s in mono.sequences}
        def occurrence(o):
            notes=seqs[o.sequence].events[o.offset:o.offset+n]
            assert len(notes)==n and notes[0].start_tick==o.start_tick
            return dict(channel=int(o.channel),start_measure=int(source_notes[notes[0].source_index]["bar"])+1,start_tick=int(o.start_tick),end_tick=int(o.end_tick),pitches=[int(e.pitch) for e in notes],onsets=[int(e.start_tick-o.start_tick) for e in notes],durations=[int(e.duration_ticks) for e in notes],source_indices=[int(e.source_index) for e in notes])
        return dict(representation=rep.value,length=n,flags=flags,occurrences=len(g.occurrences),independent=len(ind),examples=[occurrence(o) for o in ind[:4]])
    return [encode(c) for c in selected]


def continuing_passages(mono, source_notes, tpb):
    candidates=defaultdict(list); rejected=Counter(); considered=0
    for seq in mono.sequences:
        for run in split(seq.events,tpb):
            considered+=1
            if len(run)<MIN_NOTES: rejected['too_few_notes']+=1; continue
            if run[-1].end_tick-run[0].start_tick<2*tpb: rejected['too_short']+=1; continue
            if len({e.pitch for e in run})<2: rejected['constant_pitch']+=1; continue
            for e in run:
                n=source_notes[e.source_index]
                assert int(n['pitch'])==e.pitch and int(n['channel'])==seq.channel
                assert int(n['start_tick'])==e.start_tick and int(n['duration_ticks'])==e.duration_ticks
            row=describe(run,tpb); row.update(qualify([e.pitch for e in run],row)); row['channel']=seq.channel; row['sequence']=seq.identity
            row['start_measure']=int(source_notes[run[0].source_index]['bar'])+1
            row['end_attack_measure']=int(source_notes[run[-1].source_index]['bar'])+1
            candidates[seq.channel].append(row)
    key=lambda r:(-r['span_quarters'],-r['notes'],r['start_tick'],r['channel'])
    for rows in candidates.values(): rows.sort(key=key)
    # Select melodic candidates independently of figuration; no compulsory fill.
    melodic=defaultdict(list); figures=[]; labels=Counter()
    for channel,rows in candidates.items():
        for row in rows:
            labels[row['qualification']]+=1
            if row['qualification']=='continuing melodic passage candidate':
                melodic[channel].append(row)
            else:
                figures.append(row)
    selected=[]
    for rank in range(CAP):
        for row in sorted((rows[rank] for rows in melodic.values() if len(rows)>rank),key=key):
            if len(selected)<CAP: selected.append(row)
    # Keep at most two examples separately; these do not consume melody slots.
    figures=sorted(figures,key=key)[:2]
    n=sum(map(len,candidates.values()))
    assert considered==n+sum(rejected.values())
    return selected, figures, dict(labels)


def melodic_organization(analysis, source_notes, tpb):
    if tpb <= 0:
        raise ValueError("Invalid ticks per quarter")
    motives=short_motives(analysis, source_notes, tpb)
    passages, figures, counts=continuing_passages(analysis.monophonic, source_notes, tpb)
    return dict(motives=motives, passages=passages, figurations=figures,
                qualification_counts=counts)
