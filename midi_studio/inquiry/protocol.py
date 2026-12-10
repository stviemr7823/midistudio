"""Allowlisted inquiry operations and bounded, loss-explicit evidence packets."""
import json
import math
import re
from .melodic import MelodicInquiry, validate_intervals
from fractions import Fraction
from .references import extract_motive, MusicalReferences
from .recurrence import qualify_recurrence

# Required and optional argument names; no arbitrary dispatch or callbacks.
OPERATIONS = {
    'notation_passage': (('first','last','channels'), ()),
    'notation_snapshot': (('measure','beat'), ('channels',)),
    'composition_overview': ((), ()),
    'examine_harmony': (('first','last'), ('channels','family','instrument')),
    'extract_motive': (('first','last','channels'), ('length','limit')),
    'search_motive': (('reference','first','last','channels'), ('mode','tolerance_percent','proportional')),
}

MELODIC_OPERATIONS = {
    'melodic_overview': ('overview', (), ()),
    'list_motives': ('list_motives', (), ('limit','offset','intervals')),
    'motive_occurrences': ('motive_occurrences', ('analysis_id','motive_id'), ('first','last','limit','offset')),
    'motive_variants': ('motive_variants', ('analysis_id','motive_id'), ('limit','offset')),
    'melodic_passages': ('melodic_passages', ('first','last'), ('limit','offset')),
    'examine_melodic_material': ('examine_melodic_material', ('first','last'), ('channel','limit','offset')),
}
OPERATIONS.update({op:(required,optional) for op,(_,required,optional) in MELODIC_OPERATIONS.items()})

def validate_melodic_args(args):
    if 'intervals' in args: validate_intervals(args['intervals'])
    bounds = {'first':(1,1000000),'last':(1,1000000),'channel':(1,16),'limit':(1,32),'offset':(0,1000000)}
    for key,(low,high) in bounds.items():
        if key in args and (type(args[key]) is not int or not low <= args[key] <= high):
            raise ValueError('Invalid melodic argument: '+key)
    if ('first' in args) != ('last' in args):
        raise ValueError('Both melodic measures required')
    if 'first' in args and not 0 <= args['last']-args['first'] <= 63:
        raise ValueError('Melodic scope must span one to 64 MIDI-derived measures')
    for key,pattern in [('analysis_id',r'[0-9a-f]{64}'),('motive_id',r'M[0-9]{5,12}')]:
        if key in args and (type(args[key]) is not str or not re.fullmatch(pattern,args[key])):
            raise ValueError('Invalid melodic identity')

def validate_notation_scope(mapping, operation, args):
    """Validate one-based notation references without extracting or rendering."""
    if operation == 'notation_passage':
        first, last = args['first'], args['last']
        if type(first) is not int or type(last) is not int or not 1 <= first <= last <= mapping.bar_count or last-first >= 8:
            raise ValueError('Invalid notation passage: at most eight measures')
    elif operation == 'notation_snapshot':
        measure, beat = args['measure'], args['beat']
        if type(measure) is not int or not 1 <= measure <= mapping.bar_count:
            raise ValueError('Invalid notation measure')
        if type(beat) not in (int, float) or not 1 <= beat <= 255 or not math.isfinite(beat):
            raise ValueError('Invalid notation beat')
        span = mapping.measures[measure-1]
        tick = span.start_tick + (Fraction(str(beat))-1)*Fraction(4*mapping.ticks_per_beat, span.denominator)
        if not span.start_tick <= tick < span.end_tick:
            raise ValueError('Beat outside occupied measure')
    else:
        raise ValueError('Unknown notation operation')
    if 'channels' in args:
        channels = args['channels']
        if type(channels) is not list or not 1 <= len(channels) <= 15 or any(type(c) is not int or not 1 <= c <= 16 or c == 10 for c in channels) or len(set(channels)) != len(channels):
            raise ValueError('Unique pitched MIDI channels required')

def encode(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(',', ':'))

class InquiryProtocol:
    def __init__(self, broker, inspection=None, *, source_sha256=None, source_error_count=None, notation_source=None, melodic_snapshot=None):
        self.broker = broker
        self.references = MusicalReferences(broker, inspection) if inspection is not None else None
        self.source_sha256 = source_sha256
        self.source_error_count = source_error_count
        self.notation_source = notation_source
        self.melodic = MelodicInquiry(melodic_snapshot if source_sha256 else None, source_id=source_sha256)

    def request(self, request, *, max_bytes=2400, attachment_sink=None):
        if type(max_bytes) is not int or not 512 <= max_bytes <= 6000:
            raise ValueError('Invalid evidence byte budget')
        if type(request) is not dict or set(request) != {'operation','arguments'}:
            raise ValueError('Expected operation and arguments')
        op, args = request['operation'], request['arguments']
        if type(op) is not str or op not in OPERATIONS or type(args) is not dict:
            raise ValueError('Unknown operation or invalid arguments')
        if len(encode(request)) > 12000:
            raise ValueError('Request too large')
        required, optional = map(set, OPERATIONS[op])
        if not required <= args.keys() or not args.keys() <= required | optional:
            raise ValueError('Invalid argument names')
        attachment = None
        if op in MELODIC_OPERATIONS:
            validate_melodic_args(args)
            method = getattr(self.melodic, MELODIC_OPERATIONS[op][0])
            result = method() if op == 'melodic_overview' else method(**args, max_bytes=max_bytes)
        elif op in ('notation_passage', 'notation_snapshot'):
            validate_notation_scope(self.broker.mapping, op, args)
            if self.notation_source is None:
                raise ValueError('Notation backend unavailable')
            from .notation import execute_notation
            result, attachment = execute_notation(self.notation_source, op, args)
        elif op == 'composition_overview':
            result = self.broker.overview()
        elif op == 'examine_harmony':
            selectors = set(args) & {'channels','family','instrument'}
            if len(selectors) != 1 or any(args[k] is None for k in selectors):
                raise ValueError('Exactly one instrument or channel selector required')
            if 'channels' in selectors:
                result = self.broker.harmony(**args)
            elif self.references is None:
                raise ValueError('Inspection unavailable')
            else:
                result = self.references.harmony_for_instrument(**args)
        elif op == 'extract_motive':
            result = extract_motive(self.broker, **args)
        else:
            ref = args['reference']
            if type(ref) is not dict or set(ref) != {'snapshot','channel','measure','tick','pitches','durations','onset_gaps'}:
                raise ValueError('Invalid reference fields')
            tick, measure = ref['tick'], ref['measure']
            if type(tick) is not int or tick < 0 or type(measure) is not int or not 1 <= measure <= self.broker.mapping.bar_count or self.broker.mapping.tick_to_bar(tick)+1 != measure:
                raise ValueError('Invalid reference measure')
            result = qualify_recurrence(self.broker, **args)
            result['reference'] = ref
        # Keep all counts, criteria, attribution and limitations. Only trim example lists.
        result = json.loads(encode(result))
        if op == 'extract_motive':
            for candidate in result['candidates']:
                candidate['snapshot'] = self.broker.identity
        packet = {'version':1,'operation':op,'scope':{k:v for k,v in args.items() if k!='reference'},
                  'snapshot':self.broker.identity,'source_sha256':self.source_sha256,
                  'source_error_count':self.source_error_count,'omitted':{},'evidence':result}
        keys = ('examples','collective_examples','candidates','voicings')
        while len(encode(packet).encode('ascii')) > max_bytes:
            # Trim largest optional list first; preserve the first representative where possible.
            available = [k for k in keys if result.get(k)]
            if not available:
                raise ValueError('Budget insufficient for essential evidence')
            key = max(available,key=lambda k:len(encode(result[k])))
            result[key].pop()
            packet['omitted'][key] = packet['omitted'].get(key,0)+1
            flag = {'examples':'examples_truncated','collective_examples':'collective_examples_truncated','candidates':'truncated','voicings':'truncated'}[key]
            result[flag] = True
            if op in MELODIC_OPERATIONS and key == 'examples':
                result['next_offset'] = result['offset'] + len(result['examples'])
                if not result['examples']:
                    result['blocked'] = True
        encoded = encode(packet)
        if attachment is not None and attachment_sink is not None:
            attachment_sink(attachment)
        return encoded
