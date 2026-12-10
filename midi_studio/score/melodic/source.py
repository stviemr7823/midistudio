"""Tick-authoritative source adapter extracted from ML06.4b."""
from collections import Counter, defaultdict
from fractions import Fraction
from io import BytesIO
import hashlib, json
from .models import SourceEvidence, SourceNote
import mido
def compact(x): return json.dumps(x,separators=(',',':'),sort_keys=True)
# Source-specific analytical interpretation, not a modification of MIDI bytes.
REPAIR_SHA = "308d1f64a21ffee9dcff20eb241ce98d3757eb177cf62e495471c3f473572563"
REPAIR = {(4,1262):(68032,4,37,36), (4,1263):(68032,4,49,48)}
def analyze_source(data: bytes, *, expected_sha256: str | None = None, allow_reference_correction: bool = False) -> SourceEvidence:
    """Read immutable MIDI bytes; return sparse records without filesystem writes."""
    sha = hashlib.sha256(data).hexdigest()
    if expected_sha256 is not None and sha != expected_sha256:
        raise ValueError('source checksum mismatch')
    mf = mido.MidiFile(file=BytesIO(data)); q=mf.ticks_per_beat
    if mf.type not in (0,1) or q<=0: raise ValueError('requires synchronous PPQ MIDI')
    notes: list[SourceNote]=[]; meters={0:(4,4)}; meter_events=[]; programs=[]; parts={}; horizon=0; issues=[]; count=0; pairing=[]; off_count=0; corrections=[]
    for ti,tr in enumerate(mf.tracks):
        tick=0; active=defaultdict(list); prog=defaultdict(int); ambiguous=set()
        for ei,m in enumerate(tr):
            tick+=m.time; horizon=max(horizon,tick)
            if allow_reference_correction and sha==REPAIR_SHA and (ti,ei) in REPAIR:
                t,ch,old,new=REPAIR[(ti,ei)]
                if not (tick==t and m.type in ('note_on','note_off') and (m.type=='note_off' or m.velocity==0) and m.channel==ch and m.note==old and not active[(ch,old)] and len(active[(ch,new)])==1):
                    raise ValueError('source-specific correction precondition failed')
                corrections.append(dict(track=ti,event=ei,tick=tick,channel=ch,original_pitch=old,analytical_pitch=new,selected_on_event=active[(ch,new)][0][3]))
                m=m.copy(note=new)
            if m.type=='time_signature': meter_events.append((tick,ti,ei,m.numerator,m.denominator))
            elif m.type=='program_change':
                programs.append(dict(tick=tick,track=ti,channel=m.channel,previous=prog[m.channel],program=m.program,event=ei)); prog[m.channel]=m.program
            elif m.type=='note_on' and m.velocity:
                count+=1; k=(m.channel,m.note)
                if active[k]:
                    ambiguous.add(k)
                    pairing.append(dict(kind='overlapping_on',track=ti,channel=m.channel,pitch=m.note,event=ei,tick=tick,active_on_events=[z[3] for z in active[k]],same_tick=any(z[0]==tick for z in active[k])))
                active[k].append((tick,m.velocity,prog[m.channel],ei))
                parts[f'{ti}:{m.channel}']=dict(track=ti,channel=m.channel,name=tr.name,gm_drum_channel=m.channel==9)
            elif m.type in ('note_on','note_off'):
                off_count+=1; k=(m.channel,m.note)
                if not active[k]: issues.append(['unmatched_off',ti,ei,tick]); continue
                candidates=[z[3] for z in active[k]]
                a,v,p,e=active[k].pop(0)
                if k in ambiguous:
                    pairing.append(dict(kind='fifo_off_in_overlap_episode',track=ti,channel=m.channel,pitch=m.note,event=ei,tick=tick,active_on_events=candidates,selected_on_event=e))
                    if not active[k]: ambiguous.remove(k)
                if tick<=a: issues.append(['nonpositive_duration',ti,ei,tick])
                notes.append(dict(id=f'{ti}:{e}',part=f'{ti}:{m.channel}',track=ti,channel=m.channel,program=p,pitch=m.note,velocity=v,start=a,end=tick,duration=tick-a,off_event=ei))
        for k,items in active.items():
            for a,v,p,e in items: issues.append(['unmatched_on',ti,e,a])
    if allow_reference_correction and sha==REPAIR_SHA and len(corrections)!=len(REPAIR): raise ValueError('missing correction witness')
    if issues: raise ValueError(f'unqualified note pairing: {issues[:10]} (total {len(issues)})')
    if count!=len(notes) or off_count!=len(notes): raise ValueError('note event accounting failure')
    notes.sort(key=lambda n:(n['start'],n['track'],n['channel'],n['id']))
    for t,ti,ei,n,d in sorted(meter_events): meters[t]=(n,d)
    mt=sorted(meters); beats=[]; measures=[]; mi=0
    for i,t in enumerate(mt):
        n,d=meters[t]; step=Fraction(q*4,d); stop=min(horizon,mt[i+1] if i+1<len(mt) else horizon); a=Fraction(t)
        while a<stop:
            mi+=1; b=min(a+n*step,stop); measures.append((mi,a,b,n,d)); k=0; x=a
            while x<b:
                k+=1; y=min(x+step,b); beats.append((mi,k,x,y)); x=y
            a=b
    first=min((n['start'] for n in notes), default=None); first_measure=next((m for m,a,b,_,_ in measures if first is not None and a<=first<b),1)
    def tickstr(t): return int(t) if t.denominator==1 else str(t)
    def enrich(windows,isbeat):
        rows=[]; partrows=[]; cursor=0; active=[]; total_overlap=Fraction(0)
        for win in windows:
            if isbeat: m,k,a,b=win
            else: m,a,b,num,den=win; k=None
            active=[z for z in active if z['end']>a]
            while cursor<len(notes) and notes[cursor]['start']<b:
                z=notes[cursor]; cursor+=1
                if z['end']>a: active.append(z)
            def features(ns):
                ons=[z for z in ns if a<=z['start']<b]; pitches=sorted({z['pitch'] for z in ns}); pcs=sorted({p%12 for p in pitches}); coverage=sum((min(b,z['end'])-max(a,z['start']) for z in ns),Fraction(0))
                # Exact maximum simultaneous sounding notes, off before on at equal ticks.
                ev=defaultdict(int)
                for z in ns: ev[max(a,z['start'])]+=1; ev[min(b,z['end'])]-=1
                cur=peak=0
                for t,v in sorted(ev.items()): cur+=v; peak=max(peak,cur)
                return dict(sounding_note_count=len(ns),onset_count=len(ons),distinct_onset_ticks=len({z['start'] for z in ons}),unique_pitches=compact(pitches),pitch_classes=compact(pcs),lowest_pitch=min(pitches) if pitches else '',highest_pitch=max(pitches) if pitches else '',max_polyphony=peak,note_tick_coverage=tickstr(coverage),note_ids=compact([z['id'] for z in ns]),onset_ids=compact([z['id'] for z in ons]))
            base=dict(midi_measure=m,musical_measure=m-first_measure+1,start=tickstr(a),end=tickstr(b))
            if isbeat: base['beat']=k
            else: base.update(numerator=num,denominator=den,partial_measure=(b-a!=Fraction(q*4*num,den)))
            f=features(active); groups=defaultdict(list)
            for z in active: groups[z['part']].append(z)
            rows.append({**base,'active_parts':len(groups),**f}); total_overlap+=Fraction(f['note_tick_coverage'])
            for part,ns in sorted(groups.items()): partrows.append({**base,'part':part,**features(ns)})
        if sum(r['onset_count'] for r in rows)!=len(notes): raise ValueError('onset accounting failure')
        if total_overlap!=sum(n['duration'] for n in notes): raise ValueError('duration conservation failure')
        return rows,partrows
    br,bp=enrich(beats,True); mr,mp=enrich(measures,False)
    # Full opening probe covers both extended statements; no fixed ending guess.
    opening=[n for n in notes if first is not None and first<=n['start']<first+8*q]
    sounding_changes=[]
    for p in programs:
        if p['tick']==0 or p['previous']==p['program']: continue
        ns=[z for z in notes if z['track']==p['track'] and z['channel']==p['channel'] and z['start']<p['tick']+q and z['end']>p['tick']-q]
        if ns: sounding_changes.append({**p,'nearby_note_ids':[z['id'] for z in ns]})
    summary=dict(source_sha256=sha,ppq=q,horizon=horizon,notes=len(notes),parts=len(parts),beats=len(br),measures=len(mr),beat_part_rows=len(bp),measure_part_rows=len(mp),first_onset=first,first_sounding_midi_measure=first_measure,initial_silent_measures=first_measure-1,qualified_note_records_checked=False,beat_onsets=sum(r['onset_count'] for r in br),measure_onsets=sum(r['onset_count'] for r in mr),note_tick_total=sum(n['duration'] for n in notes),sounding_program_change_probes=len(sounding_changes),status='REPRESENTATION_CHECKS_PASS' if not pairing else 'REPRESENTATION_CHECKS_PASS_WITH_PAIRING_AMBIGUITY',semantics='Half-open denominator-beat windows; meter change resets grid; fractional ticks serialized exactly; raw note durations, no pedal/bend; pitched evidence includes all source notes, GM drum channel flagged; musical measure offset provisional; no melodic labels.')

    if corrections:
        summary['status']='REPRESENTATION_CHECKS_PASS_WITH_SOURCE_CORRECTION'
        summary['analytical_correction_count']=len(corrections)
    diagnostics=dict(analytical_corrections=corrections,policy='FIFO within track/channel/pitch; ambiguous episodes retained, not repaired',note_on_count=count,note_off_count=off_count,overlap_count=sum(r['kind']=='overlapping_on' for r in pairing),records=pairing)
    if not notes:
        summary['status'] = 'EMPTY_SOURCE'
    return SourceEvidence(notes, br, bp, mr, mp, opening, parts, sounding_changes, diagnostics, summary)
