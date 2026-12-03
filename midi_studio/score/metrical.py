"""Deterministic metrical activity; no inferred accent or genre."""
from fractions import Fraction as F
from bisect import bisect_right
from collections import Counter, defaultdict
from midi_studio.score.vertical import reconstruct_verticals

def grouping(n, d):
    # Conventional candidates only; no inferred irregular grouping.
    if n in (6, 9, 12) and d in (4, 8, 16):
        return (3,) * (n//3)
    if n in (2, 3, 4):
        return (1,) * n
    return None


def cells(m, ppqn, groups):
    unit = F(4*ppqn, m.denominator)
    a = m.start_tick
    result = []
    for g in groups:
        b = min(a+g*unit, m.end_tick)
        if b > a:
            result.append((a,b,g*unit))
        a = b
        if a >= m.end_tick: break
    return result


def grid_kind(phase):
    if phase == 0: return 'beat_start'
    d = phase.denominator
    if d & (d-1) == 0: return 'binary_grid'
    if d == 3: return 'thirds_grid'
    if d % 3 == 0 and (d//3) & (d//3-1) == 0:
        return 'mixed_binary_ternary_grid'
    return 'other_grid'


def analyze_meter(notes, mp, *, verticals=None, perspectives=('denominator', 'grouped', 'measure')):
    """Return exact, JSON-ready metrical evidence (Fractions retained).

    Supplied verticals must originate from the same notes and MeasureMap,
    with percussion excluded. Grouped beats are conventional candidates.
    Rows are sparse; cells include empty positions. Bass attacks count
    newly attacked notes at the lowest sounding pitch, including doublings.
    """
    perspectives = tuple(perspectives)
    if len(set(perspectives)) != len(perspectives) or any(k not in ('denominator','grouped','measure') for k in perspectives):
        raise ValueError('Invalid metrical perspectives')
    ppqn = mp.ticks_per_beat
    if verticals is None:
        verticals = reconstruct_verticals(notes, mp)
    bass_attacks = set()
    for v in verticals:
        if v.bass_pitch is None: continue
        for i in v.note_indices:
            n = notes[i]
            if int(n['start_tick']) == v.start_tick and int(n['pitch']) == v.bass_pitch:
                bass_attacks.add(i)
    # Rows are sparse by channel; empty beat cells are emitted separately.
    layouts = {}
    for kind in perspectives:
        cs = []
        for m in mp.measures:
            gs = ((1,)*m.numerator if kind == 'denominator' else
                  (m.numerator,) if kind == 'measure' else grouping(m.numerator,m.denominator))
            if gs is None: continue
            for pos,(a,b,nominal) in enumerate(cells(m,ppqn,gs),1):
                cs.append((a,b,nominal,m.index+1,pos,m.numerator,m.denominator,m.partial))
        layouts[kind] = cs
    output = {}
    for kind, cs in layouts.items():
        starts = [c[0] for c in cs]
        rows = defaultdict(lambda: {'onsets':0,'velocity_sum':0,'velocity_hist':Counter(),
            'positions':set(),'phases':Counter(),'grid':Counter(),'note_ticks':F(0),
            'carry_in':0,'bass_attacks':0,'onset_note_indices':[]})
        accepted = 0; omitted = 0; expected_ticks = F(0)
        omitted_indices = []
        # Independent accounting against supported measure regions.
        regions = []
        for m in mp.measures:
            if kind == 'grouped' and grouping(m.numerator,m.denominator) is None:
                continue
            if regions and regions[-1][1] == m.start_tick:
                regions[-1] = (regions[-1][0], m.end_tick)
            else:
                regions.append((m.start_tick,m.end_tick))
        region_ends = [b for a,b in regions]
        omitted_ticks = F(0)
        for i,n in enumerate(notes):
            s = F(int(n['start_tick'])); e=s+int(n['duration_ticks']); ch=int(n['channel'])
            if not 0 <= s <= e <= mp.total_ticks:
                raise ValueError('Invalid source note lifetime')
            q = bisect_right(region_ends,s)
            eligible_ticks = F(0)
            while q < len(regions) and regions[q][0] < e:
                a,b = regions[q]
                eligible_ticks += max(F(0),min(e,b)-max(s,a))
                q += 1
            expected_ticks += eligible_ticks
            omitted_ticks += e-s-eligible_ticks
            j=max(0,bisect_right(starts,s)-1)
            found=False
            while j<len(cs) and cs[j][0] <= max(s,e):
                a,b,nominal,*_ = cs[j]
                if a<=s<b:
                    r=rows[j,ch]; phase=(s-a)/nominal
                    r['onsets']+=1; r['velocity_sum']+=int(n['velocity']); r['velocity_hist'][int(n['velocity'])]+=1
                    r['onset_note_indices'].append(i); r['positions'].add(s); r['phases'][str(phase)]+=1; r['grid'][grid_kind(phase)]+=1
                    r['bass_attacks']+=int(i in bass_attacks)
                    found=True
                overlap=max(F(0),min(e,b)-max(s,a))
                if overlap:
                    r=rows[j,ch]; r['note_ticks']+=overlap
                    r['carry_in']+=int(s<a<e)
                j+=1
            accepted+=found; omitted+=not found
            if not found:
                omitted_indices.append(i)
        if sum(r['note_ticks'] for r in rows.values()) != expected_ticks:
            raise RuntimeError('Sounding-duration accounting failure')
        if sum(r['onsets'] for r in rows.values()) != accepted or accepted+omitted != len(notes):
            raise RuntimeError('Onset accounting failure')
        records=[]; totals=defaultdict(lambda: {'onsets':0,'velocity_sum':0,'note_ticks':F(0),'carry_in':0,'bass_attacks':0,'grid':Counter(),'phases':Counter()})
        for (j,ch),r in sorted(rows.items()):
            a,b,nominal,bar,pos,num,den,partial=cs[j]
            records.append(dict(cell=j,channel=ch,**{k:v for k,v in r.items() if k!='positions'},distinct_onsets=len(r['positions']), onset_positions=sorted(r['positions'])))
            t=totals[num,den,pos,'percussion' if ch==9 else 'pitched',partial]
            for k in ('onsets','velocity_sum','note_ticks','carry_in','bass_attacks'): t[k]+=r[k]
            for k in ('grid','phases'): t[k].update(r[k])
        exposure=Counter(); duration=defaultdict(F)
        for a,b,nominal,bar,pos,num,den,partial in cs:
            exposure[num,den,pos,partial]+=1; duration[num,den,pos,partial]+=b-a
        summary=[]
        for (num,den,pos,partial),count in sorted(exposure.items()):
            for population in ('pitched','percussion'):
                t=totals[num,den,pos,population,partial]
                ticks=duration[num,den,pos,partial]
                summary.append(dict(meter=f'{num}/{den}',position=pos,population=population,partial=partial,
                    cell_count=count,exposure_ticks=ticks,**t,
                    onsets_per_cell=t['onsets']/count,
                    mean_velocity=t['velocity_sum']/t['onsets'] if t['onsets'] else None,
                    mean_sounding_notes=float(t['note_ticks']/ticks) if ticks else None))
        output[kind]=dict(cells=[dict(start=a,end=b,nominal_ticks=n,bar_1=bar,position=p,meter=f'{num}/{den}',partial=partial) for a,b,n,bar,p,num,den,partial in cs],rows=records,summary=summary,accepted=accepted,omitted=omitted, omitted_indices=omitted_indices, omitted_note_ticks=omitted_ticks, accounted_note_ticks=expected_ticks, unsupported_measures=[m.index+1 for m in mp.measures if kind=='grouped' and grouping(m.numerator,m.denominator) is None])
    return output


