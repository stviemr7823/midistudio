"""Conservative articulation and ornament candidates from native MIDI evidence."""
from collections import Counter, defaultdict
from statistics import median
from midi_studio.score.sequences import extract_monophonic_sequences

def qualify(notes, ppqn, pedal_intervals=None):
    if ppqn <= 0:
        raise ValueError('invalid PPQN')
    pedal_intervals = pedal_intervals or {}
    result = {'articulation': [], 'accents': [], 'ornaments': []}
    extraction = extract_monophonic_sequences(notes)
    for seq in extraction.sequences:
        rows = [notes[e.source_index] for e in seq.events]
        n = len(rows)
        ticks = [int(r['start_tick']) for r in rows]
        durations = [int(r['duration_ticks']) for r in rows]
        seconds = [float(r['start_sec']) for r in rows]
        pitches = [int(r['pitch']) for r in rows]
        velocities = [int(r['velocity']) for r in rows]
        gaps = [b-a for a,b in zip(ticks,ticks[1:])]
        def emit(bucket, kind, a, b, **extra):
            result[bucket].append(dict(kind=kind, channel=seq.channel,
                start_tick=ticks[a], end_tick=ticks[b]+durations[b],
                source_indices=[e.source_index for e in seq.events[a:b+1]],
                measures=[int(rows[a]['bar']),int(rows[b]['bar'])], **extra))
        def pedal(a,b):
            return any(lo < b and hi > a for lo,hi in pedal_intervals.get(seq.channel, ()))
        labels=[]
        for i,g in enumerate(gaps):
            ratio=durations[i]/g
            label=None
            if g <= ppqn and not pedal(ticks[i],ticks[i+1]):
                if .30 <= ratio <= .60: label='detached'
                elif .80 <= ratio < .95: label='sustained'
                elif .95 <= ratio <= 1: label='connected'
            labels.append(label)
        i=0
        while i<len(labels):
            j=i+1
            while labels[i] is not None and j<len(labels) and labels[j]==labels[i] and .8*gaps[i]<=gaps[j]<=1.2*gaps[i]: j+=1
            if labels[i] and j-i>=4:
                emit('articulation',labels[i],i,j-1,interval_count=j-i,mean_ratio=round(sum(durations[k]/gaps[k] for k in range(i,j))/(j-i),3))
            i=j
        for i in range(2,n-2):
            local=velocities[i-2:i]+velocities[i+1:i+3]
            if max(gaps[i-2:i+2])<=ppqn and max(local)-min(local)<=12 and velocities[i]-median(local)>=18:
                emit('accents','local_accent',i,i,velocity=velocities[i],neighbor_median=median(local))
        def rapid(i):
            return i<len(gaps) and 0<gaps[i]<=ppqn/4 and 0<seconds[i+1]-seconds[i]<=.18
        def neighbor(a,b): return 1<=abs(a-b)<=2
        def short_prefix(i,k):
            return i+k<n and all(rapid(j) for j in range(i,i+k)) and durations[i+k]>=3*max(gaps[i:i+k])
        i=0
        while i<n:
            j=i+1
            if j<n and neighbor(pitches[i],pitches[j]):
                while j<n and rapid(j-1) and pitches[j]==pitches[i+(j-i)%2] and .75*gaps[i]<=gaps[j-1]<=1.25*gaps[i]: j+=1
                if j-i>=6:
                    emit('ornaments','trill_like',i,j-1,pitches=pitches[i:j]); i=j; continue
            if short_prefix(i,3) and pitches[i]>pitches[i+1]>pitches[i+2] and pitches[i+1]==pitches[i+3] and neighbor(pitches[i],pitches[i+1]) and neighbor(pitches[i+2],pitches[i+1]):
                emit('ornaments','turn_like',i,i+3,pitches=pitches[i:i+4]); i+=4; continue
            if short_prefix(i,2) and pitches[i]==pitches[i+2] and neighbor(pitches[i],pitches[i+1]):
                emit('ornaments','upper_mordent_like' if pitches[i+1]>pitches[i] else 'lower_mordent_like',i,i+2,pitches=pitches[i:i+3]); i+=3; continue
            if short_prefix(i,1) and neighbor(pitches[i],pitches[i+1]) and gaps[i]<=ppqn/8 and seconds[i+1]-seconds[i]<=.09:
                emit('ornaments','grace_note_like',i,i+1,pitches=pitches[i:i+2]); i+=2; continue
            i+=1
    result['coverage'] = dict(source_notes=len(notes),retained_notes=extraction.retained_note_count,overlap_excluded=len(extraction.excluded_overlapping_indices),percussion_excluded=len(extraction.excluded_percussion_indices),zero_duration_excluded=len(extraction.excluded_zero_duration_indices))
    return result


def pedal_intervals(mid):
    if mid.type == 2:
        raise ValueError('Independent type-2 tracks have no common timeline')
    events = []
    end = 0
    for ti, track in enumerate(mid.tracks):
        tick = 0
        for mi, msg in enumerate(track):
            tick += msg.time
            if msg.type == 'control_change' and msg.control in (64, 121):
                events.append((tick, ti, mi, msg.channel, msg.control == 64 and msg.value >= 64))
        end = max(end, tick)
    active = {}
    intervals = defaultdict(list)
    states = defaultdict(set)
    for tick, ti, mi, ch, down in sorted(events):
        states[tick, ch].add(down)
        if down:
            active.setdefault(ch, tick)
        elif ch in active:
            start = active.pop(ch)
            if tick > start:
                intervals[ch].append((start, tick))
    for ch, start in active.items():
        if end > start:
            intervals[ch].append((start, end))
    # Conflicting simultaneous events have ambiguous ordering across tracks.
    # Conservatively exclude duration classification for that entire channel.
    ambiguous = sorted({ch for (tick, ch), values in states.items() if len(values) > 1})
    for ch in ambiguous:
        intervals[ch] = [(0, end)]
    return dict(intervals), dict(controller_events=len(events), ambiguous_channels=ambiguous, open_at_end=sorted(active))


LIMITS = {'detached':2,'sustained':2,'connected':2,'local_accent':3,
          'trill_like':2,'mordent_like':2,'turn_like':2,'grace_note_like':2}

def category(e):
    k=e['kind']
    if k=='trill_like' and (e['note_count']>16 or e['span_quarters']>4):
        return 'extended_alternation'
    if k in ('upper_mordent_like','lower_mordent_like'):
        return 'mordent_like'
    return k

def strength(e):
    k=e['kind']
    if k=='local_accent': return e['velocity']-e['neighbor_median']
    if k in ('detached','sustained','connected'): return e['interval_count']
    if k=='trill_like': return e['note_count']
    return 0  # no unsupported ornament confidence score

def overlaps(a,b):
    return a['channel']==b['channel'] and max(a['start_tick'],b['start_tick'])<min(a['end_tick'],b['end_tick'])

def compact(e):
    return {k:v for k,v in e.items() if k!='source_indices'}

def select(d):
    groups={k:[] for k in LIMITS}
    extended=[]
    counts=Counter()
    for bucket in ('articulation','accents','ornaments'):
        for e in d['evidence'][bucket]:
            k=category(e); counts[k]+=1
            if k=='extended_alternation': extended.append(e)
            else: groups[k].append(e)
    selected={}
    for k,limit in LIMITS.items():
        remaining=sorted(groups[k],key=lambda e:(-strength(e),e['start_tick'],e['channel'],e['end_tick']))
        chosen=[]; channels=set()
        while remaining and len(chosen)<limit:
            # Prefer instrumental channel diversity within each category.
            i=next((i for i,e in enumerate(remaining) if e['channel'] not in channels),0)
            e=remaining.pop(i)
            if any(overlaps(e,x) for x in chosen): continue
            chosen.append(e); channels.add(e['channel'])
        selected[k]=[compact(e) for e in sorted(chosen,key=lambda e:(e['start_tick'],e['channel']))]
    assert len(extended)==d['summary']['long_alternations']
    assert sum(counts.values())==sum(d['summary']['counts'].values())
    assert all(len(selected[k])<=v for k,v in LIMITS.items())
    return {'specimen':d['summary']['specimen'],'coverage':d['summary']['coverage'],
            'coverage_fraction':d['summary']['coverage_fraction'],
            'candidate_counts':dict(counts),'selected':selected,
            'extended_alternation_count':len(extended),
            'pedal_channels':d['summary']['pedal_channels'],
            'extraction_error_count':d['summary']['extraction_errors']}


def articulation_characteristics(source):
    pedal, diagnostics = pedal_intervals(source.raw_midi)
    evidence = qualify(source.notes, source.ticks_per_beat, pedal)
    counts = Counter()
    extended = 0
    for bucket in ('articulation', 'accents', 'ornaments'):
        for item in evidence[bucket]:
            ch = item['channel']
            counts[item['kind']] += 1
            rows = [source.notes[i] for i in item['source_indices']]
            item['program_zero_based'] = source.channel_programs.get(ch)
            item['note_count'] = len(rows)
            item['span_quarters'] = (item['end_tick']-item['start_tick'])/source.ticks_per_beat
            item['span_seconds'] = round(float(rows[-1]['start_sec']+rows[-1]['duration_sec']-rows[0]['start_sec']),6)
            item['pedal_overlap'] = any(lo<item['end_tick'] and hi>item['start_tick'] for lo,hi in pedal.get(ch,[]))
            extended += category(item) == 'extended_alternation'
    coverage = evidence['coverage']
    total = coverage['source_notes']
    summary = dict(specimen=None, coverage=coverage,
        coverage_fraction=coverage['retained_notes']/total if total else 0,
        counts=dict(counts), long_alternations=extended,
        pedal_channels=len(pedal), extraction_errors=len(source.errors))
    result = select(dict(summary=summary,evidence=evidence))
    del result['specimen']
    return result
