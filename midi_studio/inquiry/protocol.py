"""Allowlisted inquiry operations and bounded, loss-explicit evidence packets."""
import json
from .references import extract_motive, MusicalReferences
from .recurrence import qualify_recurrence

# Required and optional argument names; no arbitrary dispatch or callbacks.
OPERATIONS = {
    'composition_overview': ((), ()),
    'examine_harmony': (('first','last'), ('channels','family','instrument')),
    'extract_motive': (('first','last','channels'), ('length','limit')),
    'search_motive': (('reference','first','last','channels'), ('mode','tolerance_percent','proportional')),
}

def encode(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(',', ':'))

class InquiryProtocol:
    def __init__(self, broker, inspection=None, *, source_sha256=None, source_error_count=None):
        self.broker = broker
        self.references = MusicalReferences(broker, inspection) if inspection is not None else None
        self.source_sha256 = source_sha256
        self.source_error_count = source_error_count

    def request(self, request, *, max_bytes=2400):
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
        if op == 'composition_overview':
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
        return encode(packet)
