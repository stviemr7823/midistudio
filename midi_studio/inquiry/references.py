"""Bounded musical reference resolution over matching note and inspection snapshots."""
from collections import Counter, defaultdict
from hashlib import sha256
from midi_studio.midi.gm_spec import GM_INSTRUMENTS
from midi_studio.midi.inspection.instrumentation import Route
from .broker import EvidenceBroker

# Orchestral strings, including ensemble patches; not the entire GM ensemble family.
STRING_PROGRAMS = frozenset(range(40, 47)) | {48, 49, 50, 51}

class MusicalReferences:
    def __init__(self, broker, inspection):
        if inspection.instrumentation is None:
            raise ValueError('Instrumentation unavailable')
        if inspection.inventory.timing_division != broker.mapping.ticks_per_beat:
            raise ValueError('Timing resolution mismatch')
        self.broker = broker
        self.inspection = inspection
        self.identity = sha256((broker.identity + repr(inspection.inventory)).encode()).hexdigest()
        self.note_keys = Counter((int(n['channel']), int(n['start_tick']), int(n['pitch'])) for n in broker.notes if int(n['duration_ticks']) > 0)
        self.onsets = defaultdict(list)
        for track in inspection.inventory.tracks:
            for event in track.events:
                if event.message_type == 'note_on' and event.value('velocity', 0) > 0:
                    self.onsets[(event.channel, event.absolute_tick, event.value('note'))].append(event)

    def harmony_for_instrument(self, first, last, *, family=None, instrument=None):
        if (family is None) == (instrument is None):
            raise ValueError('Specify one instrument or family')
        if family is not None:
            if not isinstance(family, str) or family.casefold().strip() != 'strings':
                raise ValueError('Only the orchestral strings family is supported initially')
            programs = STRING_PROGRAMS
        else:
            if not isinstance(instrument, str):
                raise ValueError('Instrument name required')
            programs = {p for p, name in GM_INSTRUMENTS.items() if name.casefold() == instrument.strip().casefold()}
            if not programs:
                raise ValueError('Unknown General MIDI instrument name')
        b = self.broker
        b._scope(first, last, [1])
        if last-first >= 8:
            raise ValueError('At most eight measures per harmony request')
        left = b.mapping.measures[first-1].start_tick
        right = b.mapping.measures[last-1].end_tick
        selected = []; unknown = 0; ambiguous = 0; matched = set()
        idx = self.inspection.instrumentation
        for i, n in enumerate(b.notes):
            ch, tick, pitch, duration = (int(n[k]) for k in ('channel','start_tick','pitch','duration_ticks'))
            if ch == 9 or duration <= 0 or tick >= right or tick+duration <= left:
                continue
            events = self.onsets.get((ch,tick,pitch), ())
            if len(events) != 1 or self.note_keys[(ch,tick,pitch)] != 1:
                ambiguous += 1; continue
            e = events[0]; route = Route(e.midi_port, ch)
            if any(a.route == route and a.tick == tick for a in idx.ambiguities):
                ambiguous += 1; continue
            state = idx.state_at_event(route, e.identity)
            if state.program is None or state.active_msb is not None and state.active_msb.value != 0 or state.active_lsb is not None and state.active_lsb.value != 0:
                unknown += 1; continue
            if state.program.value in programs:
                selected.append(i); matched.add((ch+1,state.program.value))
        # Detect inspection onsets absent from the note snapshot within this passage.
        missing = sum(len(events) for (ch,tick,pitch), events in self.onsets.items()
                      if ch != 9 and left <= tick < right and (ch,tick,pitch) not in self.note_keys)
        if not selected:
            return {'snapshot':self.identity,'status':'no_attributed_notes','unknown_notes':unknown,'ambiguous_notes':ambiguous,'complete':False,'missing_inspection_onsets':missing}
        scoped = EvidenceBroker(b.notes[selected], b.mapping)
        result = scoped.harmony(first,last,sorted({ch for ch,p in matched}))
        result.update(snapshot=self.identity, status='ok', complete=not (unknown or ambiguous or missing), missing_inspection_onsets=missing, unknown_notes=unknown, ambiguous_notes=ambiguous,
                      instruments=[{'channel':ch,'program':p,'name':GM_INSTRUMENTS[p]} for ch,p in sorted(matched)],
                      attribution='Encoded program at note onset; GM reference only; nonzero banks and ambiguous onsets excluded; not actual SoundFont identity; caller must supply corresponding snapshots')
        return result


def extract_motive(broker, first, last, channels, length=4, limit=8):
    notes = broker._scope(first,last,channels)
    if last-first >= 8 or type(length) is not int or not 3 <= length <= 16 or type(limit) is not int or not 1 <= limit <= 12:
        raise ValueError('Invalid extraction bounds')
    left=broker.mapping.measures[first-1].start_tick; right=broker.mapping.measures[last-1].end_tick
    lanes=defaultdict(lambda:defaultdict(list))
    for n in notes:
        t=int(n['start_tick']); d=int(n['duration_ticks'])
        if left<=t<right and d>0:
            lanes[int(n['channel'])+1][t].append((int(n['pitch']),d))
    candidates=[]; skipped=0
    for ch,lane in sorted(lanes.items()):
        ticks=sorted(lane)
        for i in range(len(ticks)-length+1):
            ts=ticks[i:i+length]
            if any(len(lane[t])!=1 for t in ts):
                skipped+=1; continue
            ps,ds=zip(*(lane[t][0] for t in ts))
            candidates.append({'channel':ch,'measure':broker.mapping.tick_to_bar(ts[0])+1,'tick':ts[0], 'pitches':list(ps),'durations':list(ds),'onset_gaps':[b-a for a,b in zip(ts,ts[1:])]})
    candidates.sort(key=lambda c:(c['tick'],c['channel']))
    return {'snapshot':broker.identity,'measures':[first,last],'candidate_count':len(candidates),'candidates':candidates[:limit],'truncated':len(candidates)>limit,'ambiguous_windows_skipped':skipped,'definition':'Consecutive unambiguous single-note onset windows; not inferred motives; durations may extend beyond passage'}
