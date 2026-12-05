"""Independent presentation products; no analysis or storage mutation."""
import json

def export_report_evidence(evidence, analysis_id, pipeline_version, *, compact=False):
    envelope = {
        "export_format": "midistudio-report-evidence-v1",
        "pipeline_version": pipeline_version,
        "analysis_id": analysis_id,
        "evidence_scope": "report_projection",
        "evidence": evidence,
    }
    options = dict(ensure_ascii=False, allow_nan=False, sort_keys=True)
    if compact:
        options["separators"] = (",", ":")
    else:
        options["indent"] = 2
    return json.dumps(envelope, **options)

def render_general_summary(e):
    s=e['source']; a=e['additional_theory']; ch=e['channels']; paragraphs=[]
    def instrument(c): return ch[str(c)]['gm_name'] + f' (channel {int(c)+1})'
    def pitches(ps): return '–'.join(('C','C#','D','Eb','E','F','F#','G','Ab','A','Bb','B')[p%12] for p in ps)
    def span(x): return f"measures {x['start_measure']}–{x['end_measure']}"
    names=list(dict.fromkeys(v['gm_name'] for v in ch.values() if v['note_count']))
    meters=list(dict.fromkeys(f"{m['numerator']}/{m['denominator']}" for m in e['chronology']['time_signatures']))
    rates=[x['bpm'] for x in e['chronology']['tempo_map']]
    p=f"The MIDI composition spans {s['measure_count']} measures and lasts approximately {s['duration_seconds']/60:.1f} minutes. "
    p+='Instrument sounds include '+', '.join(names[:8])+(' and others' if len(names)>8 else '')+'. '
    if meters:p+='Recorded meter: '+', '.join(meters)+'. '
    if rates:p+=f"The recorded quarter-note tempo {'is '+format(rates[0],'.0f') if min(rates)==max(rates) else 'ranges from '+format(min(rates),'.0f')+' to '+format(max(rates),'.0f')} BPM."
    paragraphs.append(p.strip())
    p=[]; candidates=e['global_tonality']['candidates']
    if candidates:p.append('The leading overall tonal candidate is '+candidates[0]['tonic']+' '+candidates[0]['mode']+'. This is a tonal estimate, not a confirmed key throughout the piece.')
    for x in a['scale_characteristics']['selected'][:1]:
        c=x['candidates'][0]; labels=c['reference_root_labels'] or c['possible_labels']; l=labels[0];p.append(f"In {span(x)}, the pitch collection is compatible with {l['root']} {l['scale']} ({c['membership']:.0%} weighted membership); other interpretations may be possible.")
    h=a['harmonic_passages']
    if h:
        x=h[0]; labels=list(dict.fromkeys(c['label'] for c in x['representative_chords'] if c['label']))[:3]
        if labels:p.append(f"Representative harmonic observations in {span(x)} include "+', '.join(labels)+'.')
    if p:paragraphs.append(' '.join(p))
    p=[]; m=a['melodic_organization']
    if m['motives']:
        x=m['motives'][0]; y=x['examples'][0];p.append(f"A recurring {x['length']}-note motive candidate in {instrument(y['channel'])} uses {pitches(y['pitches'])}, with an example at measure {y['start_measure']}.")
    if m['figurations']:
        x=m['figurations'][0];p.append(f"Continuing figuration is represented in {instrument(x['channel'])} through measure {x['end_attack_measure']}.")
    examples=a['accompaniment']['examples']; kinds=list(dict.fromkeys(x['kind'] for x in examples))
    for kind in kinds[:2]:
        x=next(x for x in examples if x['kind']==kind);p.append(f"A {kind.replace('_', ' ')} pattern candidate occurs in {instrument(x['channel'])}, {span(x)}.")
    r=a['structural_recurrence']['relationships']
    if r:
        x=r[0];p.append(f"Recurring passage evidence connects measures {x['source_start_measure']}–{x['source_end_measure']} with {x['target_start_measure']}–{x['target_end_measure']}, without establishing a formal label.")
    if p:paragraphs.append(' '.join(p))
    p=[]; ex=a['expressive_characteristics']
    for x in ex['tempo_trends'][:1]:p.append(f"A progressive tempo change from {x['initial']:.0f} to {x['final']:.0f} BPM occurs around measures {x['start_bar']}–{x['end_bar']}.")
    for x in ex['abrupt_passages'][:1]:p.append(f"Discrete tempo indications in measures {x['start_bar']}–{x['end_bar']} range from {x['minimum']:.0f} to {x['maximum']:.0f} BPM.")
    trends = ex['dynamic_trends']
    selected = []
    for direction in ('rising', 'falling'):
        matching = [x for x in trends if x['direction'] == direction]
        if matching: selected.append(max(matching, key=lambda x: abs(x['final']-x['initial'])))
    if not selected: selected = ex['dynamic_contrasts'][:2]
    for x in selected:p.append(f"In {instrument(x['channel'])}, measures {x['start']}–{x['end']}, mean attack velocity changes from {x['initial']:.0f} to {x['final']:.0f}.")
    art=a['articulation_characteristics'];sel=art['selected']
    for kind in ('detached','sustained','connected','trill_like','mordent_like','turn_like','grace_note_like','local_accent'):
        if sel.get(kind):
            x=sel[kind][0];p.append(f"A {kind.replace('_',' ').replace(' like','-like')} candidate occurs in {instrument(x['channel'])}, measures {x['measures'][0]}–{x['measures'][-1]}.")
            if len(p)>=6:break
    if p:paragraphs.append(' '.join(p)+' These are MIDI performance characteristics, not recovered written markings or acoustic loudness.')
    cov=art['coverage'];p=f"The conservative monophonic analysis retains {cov['retained_notes']:,} of {cov['source_notes']:,} notes ({art['coverage_fraction']:.1%}). It may miss polyphonic melodic and articulation evidence."
    if e['extraction_errors']:p+=f" MIDI extraction records {len(e['extraction_errors'])} anomalies; their effect on duration interpretation is not quantified."
    if a['playability']['examples']:p+=' Instrument-range advisory example: '+a['playability']['examples'][0]['summary']+'. These checks are advisory.'
    paragraphs.append(p)
    return '\n\n'.join(paragraphs)+'\n'

