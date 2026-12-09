"""Local, immutable notation attachments; bounded evidence only goes to the LM."""
from dataclasses import dataclass
from midi_studio.score.notation import NotationExcerpt
from midi_studio.score.notation_extract import extract_multi_part_notation, UnsupportedPassage
from midi_studio.score.notation_snapshot import extract_harmonic_snapshot

@dataclass(frozen=True)
class NotationAttachment:
    operation: str
    excerpt: NotationExcerpt


def execute_notation(source, operation, args):
    channels = tuple(c-1 for c in args['channels']) if 'channels' in args else None
    try:
        if operation == 'notation_snapshot':
            excerpt = extract_harmonic_snapshot(source, measure=args['measure'], beat=args['beat'], channels=channels)
        elif operation == 'notation_passage':
            excerpt = extract_multi_part_notation(source, channels=channels, start_measure=args['first'], end_measure=args['last'], rhythmic=True)
        else:
            raise ValueError('Unknown notation operation')
    except (UnsupportedPassage, ValueError) as exc:
        return {'status':'unavailable','reason':str(exc)[:240]}, None
    pitches = sorted({p.midi_pitch for s in excerpt.staves for m in s.measures for e in m.events for p in e.pitches})
    evidence = {'status':'available','pitches':pitches,'limitation':'Exact MIDI note lifetimes; no pedal inference' if operation == 'notation_snapshot' else 'Inferred rhythmic values; not original score'}
    if operation == 'notation_passage':
        examples=[]; count=0
        for channel, staff in zip(args['channels'],excerpt.staves):
            for measure in staff.measures:
                for event in measure.events:
                    if not event.pitches: continue
                    count += 1
                    if len(examples)<8:
                        examples.append({'channel':channel,'measure':measure.number,'onset':str(event.onset),'duration':str(event.duration),'pitches':[p.midi_pitch for p in event.pitches]})
        evidence.update(examples=examples,event_count=count,examples_truncated=count>len(examples))
    return evidence, NotationAttachment(operation,excerpt)
