"""Opt-in structured musical briefing preparation; no cache or LM access."""
from collections import defaultdict
from .theory_report import tonal_label, pitch_name, musical_tempo, musical_meter, summarize_tempo
from midi_studio.score.attack_representation import build_attack_representation
from midi_studio.score.motivic_recurrence import analyze_motivic_recurrence
from midi_studio.score.motivic_relationships import analyze_motivic_relationships
from midi_studio.score.motivic_qualification import qualify_motives
from midi_studio.score.harmonic_figuration import analyze_figuration, analyze_bass
from midi_studio.score.pedal_qualification import qualify_pedals

def compact_motives(d):
    e=d['evidence']; r=e['recurrence']; q=e['qualification']; rel=e['relationships']
    groups=defaultdict(list)
    for p in r['patterns']:
        groups[(p['view'],tuple(p['intervals']),tuple(p['reference_spacing']))].append(p)
    def examples(rows):
        # Exact time and octave-equivalent pitch grouping only; no fuzzy merging.
        g=defaultdict(dict)
        for x in rows:
            k=(tuple(x['ticks']),tuple(n%12 for n in x['pitches']))
            g[k][(x['channel'],tuple(x['source_indices']))]=x
        out=[]
        for k, members in sorted(g.items()):
            xs=list(members.values()); a=xs[0]
            out.append(dict(ticks=a['ticks'],measures=a['measures'],witnesses=[{k:x[k] for k in ('channel','pitches','source_indices','detached')} for x in xs]))
        return out
    def spread(xs,n=4):
        return xs if len(xs)<=n else [xs[round(i*(len(xs)-1)/(n-1))] for i in range(n)]
    families=[]
    for key,ps in groups.items():
        xs=examples(x for p in ps for x in p['examples'])
        counts=defaultdict(int)
        for p in ps: counts[p['channel']]+=p['independent_count']
        families.append(dict(view=key[0],intervals=key[1],spacing=key[2],channel_pattern_counts=dict(counts),retained_distinct_examples=len(xs),examples=spread(xs)))
    # Separate conservative view from outlines; ranking by witnessed appearances, not theme importance.
    families.sort(key=lambda f:(-f['retained_distinct_examples'], -len(f['channel_pattern_counts']),f['view'],f['intervals'],f['spacing']))
    chosen=[]
    for view,cap in [('single_attack',6),('upper_outline',3),('lower_outline',3)]:
        chosen.extend([f for f in families if f['view']==view][:cap])
    # Preserve qualified anchors and relationship provenance without duplicating entire records.
    registry={}
    def ref(x):
        key=(x['channel'],tuple(x['source_indices']))
        if key not in registry: registry[key]=(len(registry),x)
        return registry[key][0]
    def appearance(a):
        return dict(anchor=ref(a['anchor']),intervals=a['intervals'],channels=a['channels'],witnesses=[ref(x) for x in a['witnesses']],rhythmic_value=a['rhythmic_value'],staccato=a['staccato'])
    ap=[appearance(a) for a in q['appearances']]
    va=[[appearance(a) for a in pair] for pair in q['variations']]
    re=[dict(kind=x['kind'],first=ref(x['first']),second=ref(x['second']),first_view=x['first_view'],second_view=x['second_view']) for x in rel['examples']]
    return dict(format='motivic-projection-v1',source=d['summary']['source'],sha256=d['summary']['sha256'],statistics={k:d['summary'][k] for k in ('examined_windows','qualified_patterns','retained_patterns','dropped_windows','relationship_counts','qualification_counts','extraction_diagnostics')},available_family_count=len(families),families=chosen,qualified_appearances=ap,variations=va,relationships=re,witness_registry=[x for _,x in registry.values()],limitations=['Projection of previously retained examples only; no full occurrence census or thematic ranking.','Exact spacing families; no new tolerant clustering.','Channel counts may overlap across views; do not sum as independent musical statements.','Examples distributed within available retained evidence, not necessarily throughout the composition.'])

def project_observations(m, h):
    s=h['summary']; e=h['evidence']
    if (m['source'],m['sha256']) != (s['source'],s['sha256']):
        raise ValueError('Specimen identity mismatch')
    obs=[]
    def add(kind, measures, text, refs, **details):
        obs.append(dict(kind=kind, measures=sorted(set(measures)), text=text, refs=refs, **details))
    registry=m['witness_registry']
    # Prefer reinforced, qualified staccato examples; retain chronological order.
    selected=sorted(enumerate(m['qualified_appearances']),key=lambda z:(-len(z[1]['channels']),not z[1]['staccato'],registry[z[1]['anchor']]['ticks'][0]))[:6]
    for i,a in sorted(selected,key=lambda z:registry[z[1]['anchor']]['ticks'][0]):
        w=registry[a['anchor']]; parts=len(a['channels']); intervals=a['intervals']; rhythm=a['rhythmic_value']
        text='Four-note figure'
        if intervals[:2]==[0,0] and intervals[2]:
            n=intervals[2]; name={1:'semitone',2:'whole tone',3:'minor third',4:'major third',5:'perfect fourth',7:'perfect fifth',12:'octave'}.get(abs(n),f'{abs(n)} semitones')
            text=f'Three repeated notes followed by a {"descending" if n<0 else "ascending"} interval ({name}; inferred from MIDI pitch distance)'
        if a['staccato']: text+='; first three notes exhibit staccato articulation'
        if rhythm: text+=f'; {rhythm} motion'
        if parts>1: text+=f'; unison/octave reinforcement across {parts} MIDI channels'
        add('qualified_figure',w['measures'],text,[f'motivic/qualified_appearances/{i}'],pitches=w['pitches'],channels=a['channels'],witnesses=a['witnesses'])
    for i,pair in enumerate(m['variations'][:3]):
        a,b=pair; wa,wb=(registry[x['anchor']] for x in pair)
        add('intervallic_variation',wa['measures']+wb['measures'],'Rhythmically related figures with a narrowly altered interval (candidate variation)',[f'motivic/variations/{i}'],intervals=[a['intervals'],b['intervals']])
    for i,r in [(i,r) for i,r in enumerate(m['relationships']) if r['kind']=='overlapping_related_entry'][:2]:
        a,b=registry[r['first']],registry[r['second']]
        add('related_entries',a['measures']+b['measures'],'Overlapping related entries; possible imitation, not established independent voices',[f'motivic/relationships/{i}'],views=[r['first_view'],r['second_view']])
    figs=e['figuration']['examples']; picks=sorted(set(round(i*(len(figs)-1)/5) for i in range(6))) if len(figs)>6 else range(len(figs))
    for i in picks:
        f=figs[i]; add('triadic_figuration',[f['start_measure'],f['end_attack_measure']],f"Recurring broken-chord figuration outlining a {f['quality']} triad",[f'harmonic/figuration/examples/{i}'],root_pc=f['root_pc'],pitches=f['pitches'],cycles=f['cycles'],note_ids=f['note_ids'])
    ranges={(x['channel'],x['pitch'],x['start_tick'],x['end_tick']):x['measures'] for x in e['pedal_measure_ranges']}
    pedals=e['pedals']['examples']; chosen=sorted(enumerate(pedals),key=lambda z:(z[1]['classification']=='sustained_bass',-(z[1]['end_tick']-z[1]['start_tick'])))[:4]
    for i,p in chosen:
        measures=ranges[(p['channel'],p['pitch'],p['start_tick'],p['end_tick'])]; label=p['classification'].replace('_',' ')
        add('bass',measures,label+('; continuous octave reinforcement' if p['continuous_octave_pitches'] else '')+('; changing upper pitch collections' if len(p['upper_collections'])>1 else ''),[f'harmonic/pedals/examples/{i}'],pitch=p['pitch'],octaves=p['continuous_octave_pitches'],tonal_source=p['tonal_source'],tonic_pc=p['tonic_pc'],mode=p['mode'],note_ids=p['bass_note_ids']+p['octave_note_ids'])
    return dict(format='musical-observations-v1',source=s['source'],sha256=s['sha256'],observations=obs,limitations=['Selected retained evidence only; absence is not proof of absence.','Pitch distances do not establish enharmonic spelling or written articulation.','Triadic figures and changing pitch collections do not establish complete harmonic progressions.','Related entries do not establish thematic importance or independent voices.'])


def prepare_musical_briefing(evidence, notes, mapping, overall, windows):
    """Consume the same extraction and tonal results as analyze_theory.

    Return separately retained evidence and a smaller reporting view. No
    extraction, report parsing, persistence, or provider calls occur here.
    """
    from .theory_pipeline import normalize
    source = evidence['source']
    identity = {'source': source['source_name'], 'sha256': source['midi_sha256']}
    rep = build_attack_representation(notes, mapping)
    r = analyze_motivic_recurrence(rep)
    rel = analyze_motivic_relationships(rep)
    q = qualify_motives(rep)
    if r.examined_windows != rel.examined_windows:
        raise ValueError('Motivic window coverage mismatch')
    summary = {**identity, 'examined_windows': r.examined_windows,
        'qualified_patterns': r.qualified_count, 'retained_patterns': len(r.patterns),
        'dropped_windows': r.dropped_windows, 'relationship_counts': dict(rel.counts),
        'qualification_counts': dict(q.counts), 'extraction_diagnostics': evidence['extraction_errors']}
    m = compact_motives(normalize({'summary':summary,'evidence':{
        'recurrence':r, 'relationships':rel, 'qualification':q}}))
    fig = analyze_figuration(rep)
    bass = analyze_bass(rep)
    pedals = qualify_pedals(rep,bass,windows=windows,overall=overall)
    ranges = [{'channel':s.channel,'pitch':s.pitch,'start_tick':s.start_tick,
        'end_tick':s.end_tick,'measures':[i for i,bar in enumerate(mapping.measures,1)
            if bar.start_tick<s.end_tick and bar.end_tick>s.start_tick]} for s in pedals['examples']]
    h = normalize({'figuration':fig,'bass':bass,'pedals':pedals,'pedal_measure_ranges':ranges})
    obs = project_observations(m, {'summary':identity,'evidence':h})
    retained = normalize({'motivic':m,'harmonic':h,'observations':obs})
    briefing = build_briefing(evidence, retained['observations'], motivic=retained['motivic'])
    return {'evidence':retained,'briefing':briefing,'summary':render_summary(briefing)}


def spread(rows, cap):
    if len(rows)<=cap:
        return list(rows)
    return [rows[round(i*(len(rows)-1)/(cap-1))] for i in range(cap)]


# Provider-facing fields only. Full theory and retained witnesses remain untouched.
_REPORT_FIELDS = {
    'passages': 'channel start_measure end_attack_measure notes contour compass_semitones pitch_min pitch_max stepwise_share leap_share repeated_share qualification',
    'figurations': 'channel start_measure end_attack_measure notes contour compass_semitones cycle_coverage qualification',
    'tempo_trends': 'start_bar end_bar start end direction initial final minimum maximum',
    'abrupt_passages': 'start_bar end_bar initial final minimum maximum returned_near_initial',
    'dynamic_trends': 'channel start end direction initial final',
    'dynamic_contrasts': 'channel start end initial final',
    'accompaniment': 'channel start_measure end_measure kind view cycles changed_cycles pitch cell',
    'relationships': 'source_start_measure source_end_measure target_start_measure target_end_measure evidence_basis evidence_mode pitch_class_shift relationship_id',
    'articulation': 'channel measures kind mean_ratio note_count pedal_overlap velocity neighbor_median',
    'rhythmic_passages': 'start end meter features',
    'structural_boundaries': 'bar_1 families scales',
    'harmonic_passages': 'start_measure end_measure classified_duration_share representative_chords',
    'tempo_changes': 'measure bpm',
}


def _round_numbers(value):
    if isinstance(value,float):
        return round(value,3)
    if isinstance(value,dict):
        return {k:_round_numbers(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):
        return [_round_numbers(v) for v in value]
    return value


def _pick(row, fields):
    return {k:row[k] for k in fields.split() if k in row}


def _report_row(row, kind):
    out = _pick(row, _REPORT_FIELDS[kind])
    if kind == 'harmonic_passages':
        out['representative_chords'] = [_pick(c,'measure label root_pc bass_pc inversion')
            for c in spread(row.get('representative_chords',[]), 2)]
    return out


def measure_ranges(measures):
    ranges=[]
    for m in sorted(set(measures)):
        if ranges and m == ranges[-1][1]+1:
            ranges[-1][1]=m
        else:
            ranges.append([m,m])
    return ', '.join(str(a) if a==b else f'{a}–{b}' for a,b in ranges)


def compact_reporting_view(briefing):
    """Reduce reporting payload only; preserve selected observation references."""
    b = dict(briefing)
    b['channels'] = [_pick(c,'channel_index display_channel gm_name program note_count is_percussion') for c in b['channels']]
    selections = {}
    for key, section in b['selected_evidence'].items():
        if key == 'articulation':
            selections[key] = {'coverage':section.get('coverage'), 'selected':{
                k:[_report_row(row,'articulation') for row in rows] for k,rows in section['selected'].items()}}
        elif 'available' in section:
            selections[key] = {'available':section['available'], 'examples':[_report_row(row,key) for row in section['examples']]}
        else:
            selections[key] = {k:{'available':v['available'], 'examples':[_report_row(row,'accompaniment' if key=='accompaniment' else k) for row in (v['examples'] if key=='structural_recurrence' else spread(v['examples'],4))]} for k,v in section.items()}
    b['selected_evidence'] = selections
    b['tonal_run_columns'] = ['start_measure','end_measure','key','status','window_count','correlation_range']
    b['tonal_runs'] = [[r[k] for k in b['tonal_run_columns']] for r in b['tonal_runs']]
    # Preserve original family identity and reference, but omit repeated per-part counts.
    b['motivic_families'] = [_pick(f,'view intervals spacing retained_distinct_examples examples ref') for f in b['motivic_families']]
    for f in b['motivic_families']:
        f['examples'] = spread(f['examples'],2)
    b['observations'] = [dict(o, measures=measure_ranges(o['measures'])) if isinstance(o['measures'],list) else dict(o) for o in b['observations']]
    b['format'] = 'musical-briefing-v2'
    b['limitations'] = list(b['limitations']) + ['Reporting projection rounds numerical values; detailed witnesses remain in retained evidence. Tonal-run columns describe each positional row.']
    return _round_numbers(b)


def build_briefing(evidence, observations, *, motivic=None):
    source = evidence['source']
    if (observations['source'],observations['sha256']) != (source['source_name'],source['midi_sha256']):
        raise ValueError('Specimen identity mismatch')
    extra = evidence['additional_theory']
    runs = []
    for w in evidence['tonal_windows']:
        c = w['candidates'][0] if w['candidates'] else None
        key = tonal_label(c) if c else None
        if runs and (runs[-1]['key'],runs[-1]['status']) == (key,w['status']) and w['start_measure']<=runs[-1]['end_measure']+1:
            row = runs[-1]
            row['end_measure'] = max(row['end_measure'],w['end_measure'])
            row['window_count'] += 1
            if c:
                row['correlation_range'] = [min(row['correlation_range'][0],c['correlation']),max(row['correlation_range'][1],c['correlation'])]
        else:
            runs.append({'start_measure':w['start_measure'],'end_measure':w['end_measure'],'key':key,'status':w['status'],'window_count':1,'correlation_range':[c['correlation']]*2 if c else None})
    channels = [{'channel_index':int(ch),'display_channel':int(ch)+1,**{k:row[k] for k in ('gm_name','program','note_count','is_percussion','activity','avg_velocity') if k in row}} for ch,row in sorted(evidence['channels'].items(),key=lambda x:int(x[0]))]
    selections = {}
    for key,fields in [('expressive_characteristics',('tempo_trends','abrupt_passages','dynamic_trends','dynamic_contrasts')),('melodic_organization',('passages','figurations')),('accompaniment',('examples',)),('structural_recurrence',('relationships',))]:
        data = extra.get(key) or {}
        selections[key] = {f:{'available':len(data.get(f,[])),'examples':spread(data.get(f,[]),6)} for f in fields}
    art = extra.get('articulation_characteristics') or {}
    selections['articulation'] = {'coverage':art.get('coverage'), 'selected':{k:spread(v,4) for k,v in art.get('selected',{}).items()}}
    for key in ('rhythmic_passages','structural_boundaries','harmonic_passages','tempo_changes'):
        rows = extra.get(key,[])
        selections[key] = {'available':len(rows),'examples':spread(rows,8)}
    measures = evidence.get('measure_evidence', [])
    meters = sorted({tuple(row['meter']) for row in measures})
    tempo = summarize_tempo(evidence['chronology']['tempo_map'], measures,
                            source.get('ticks_per_beat', 1))
    # Keep exact observation references in the retained evidence, not duplicate
    # the full witness registry in the provider-facing projection.
    obs = [{k:v for k,v in row.items() if k not in ('witnesses','note_ids')} for row in observations['observations']]
    families = []
    if motivic is not None:
        if (motivic['source'],motivic['sha256']) != (source['source_name'],source['midi_sha256']):
            raise ValueError('Motivic identity mismatch')
        for i,f in enumerate(motivic['families']):
            families.append({k:f[k] for k in ('view','intervals','spacing','channel_pattern_counts','retained_distinct_examples')} | {
                'examples':[{'measures':x['measures'],'pitches':x['witnesses'][0]['pitches'],
                    'channels':sorted({w['channel'] for w in x['witnesses']})} for x in f['examples']],
                'ref':f'motivic/families/{i}'})
    from .theory_pipeline import normalize
    return compact_reporting_view(normalize({'format':'musical-briefing-v2','source':source,'global_tonality':evidence['global_tonality'],
        'tonal_runs':runs,'channels':channels,'channel_convention':'channel indices are zero-based; display_channel is one-based',
        'meters':[list(m) for m in meters], 'tempo_summary':tempo,
        'meter_changes':evidence['chronology']['time_signatures'],'declared_keys':evidence['chronology']['key_signatures'],
        'initial_tempo':evidence['chronology']['tempo_map'][:1], 'observations':obs, 'motivic_families':families,'selected_evidence':selections,
        'extraction_diagnostics':evidence['extraction_errors'], 'limitations':evidence['limitations']+observations['limitations']+
        ['Selected examples are not exhaustive. Tonal runs combine overlapping windows, not formal sections.']}))


def render_summary(briefing):
    """Conservative local fallback from the same structured briefing."""
    source = briefing['source']
    lines = ['# Musical summary','',f"{source['measure_count']} measures; {len(briefing['channels'])} active MIDI channel{'s' if len(briefing['channels']) != 1 else ''}."]
    candidates = briefing['global_tonality']['candidates']
    if candidates:
        lines.append('Leading tonal interpretation: '+tonal_label(candidates[0])+'.')
    meters = briefing['meters']
    if meters:
        lines.append('Meter: '+', '.join(musical_meter(*m) for m in meters)+'.')
    tempo = briefing['tempo_summary']
    if tempo:
        # Multiple meters can have different beat units; do not invent a single one.
        term = musical_tempo(tempo['prevailing'], meters) if len(meters)==1 else ''
        lines.append(f"Prevailing quarter-note tempo: {tempo['prevailing']:.1f} BPM" + (f'; measured MIDI tempo ({term}), not a score marking.' if term else '.'))
    instruments = sorted({c['gm_name'] for c in briefing['channels'] if c.get('gm_name')})
    if instruments:
        lines.append('Instrumentation: '+', '.join(instruments)+'.')
    for o in briefing['observations']:
        text = o['text'].replace('a ascending', 'an ascending').replace('eighth note motion','eighth-note motion')
        if 'pitches' in o:
            text += ' ('+'–'.join(pitch_name(p) for p in o['pitches'])+')'
        if 'pitch' in o:
            pitches = [pitch_name(p) for p in [o['pitch']]+o.get('octaves',[])]
            if o.get('tonal_source') == 'overall' and candidates and o.get('mode') == candidates[0].get('mode'):
                tonic = candidates[0]['tonic'].replace('-', 'b')
                letters = 'CDEFGAB'; natural = dict(zip(letters,(0,2,4,5,7,9,11)))
                if tonic and tonic[0] in letters and tonic[1:] in ('','#','b'):
                    pc = (natural[tonic[0]] + {'':0,'#':1,'b':-1}[tonic[1:]]) % 12
                    if pc == o.get('tonic_pc'):
                        degree = 4 if o['pitch'] % 12 == (pc+7)%12 and 'dominant pedal' in text else 0 if o['pitch']%12==pc and 'tonic pedal' in text else None
                        if degree is not None:
                            letter = letters[(letters.index(tonic[0])+degree)%7]
                            diff = (o['pitch']%12-natural[letter]+6)%12-6
                            if abs(diff)<=1:
                                pitches = [letter+{-1:'b',0:'',1:'#'}[diff]+str((p-natural[letter]-diff)//12-1) for p in [o['pitch']]+o.get('octaves',[])]
            text += ' ('+', '.join(pitches)+')'
        ms = o['measures']
        loc = measure_ranges(ms) if isinstance(ms,list) else ms
        line = f'- Measures {loc}: {text}.'
        if line not in lines:
            lines.append(line)
    lines += ['', 'Selected MIDI-derived observations; not a complete score analysis or definitive formal classification.']
    return '\n'.join(lines)+'\n'
