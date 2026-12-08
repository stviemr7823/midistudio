"""Read-only LC02.1 inquiry prototype; explicit scopes and count semantics."""
from collections import Counter, defaultdict
from hashlib import sha256
from fractions import Fraction
import numpy as np
from midi_studio.score.measure_harmony import MeasureHarmonyEvaluator


class EvidenceBroker:
    def __init__(self, notes, mapping):
        self.notes = np.array(notes, copy=True)
        self.notes.flags.writeable = False
        self.mapping = mapping
        self.identity = sha256(self.notes.tobytes() + repr(mapping).encode()).hexdigest()
        if len(notes) > 1000000:
            raise ValueError('Note limit exceeded')

    def _scope(self, first, last, channels):
        if type(first) is not int or type(last) is not int or not 1 <= first <= last <= self.mapping.bar_count:
            raise ValueError('Invalid one-based measure range')
        if not isinstance(channels, (list, tuple)) or not channels or any(type(c) is not int or not 1 <= c <= 16 or c == 10 for c in channels):
            raise ValueError('Explicit pitched MIDI channels 1–16 required')
        return self.notes[np.isin(self.notes['channel'], [c-1 for c in channels])]

    def overview(self):
        return {'snapshot': self.identity, 'measures': self.mapping.bar_count,
                'ppqn': self.mapping.ticks_per_beat,
                'note_counts_by_channel': dict(sorted(Counter(int(n['channel'])+1 for n in self.notes).items()))}

    def harmony(self, first, last, channels):
        scoped = self._scope(first, last, channels)
        if last-first >= 8:
            raise ValueError('At most eight measures per harmony request')
        evaluator = MeasureHarmonyEvaluator(scoped, self.mapping, cache_capacity=0)
        groups = Counter(); examples = defaultdict(list)
        # Count attacks, not changes caused solely by releases or measure boundaries.
        attacks = {int(n['start_tick']) for n in scoped if int(n['duration_ticks']) > 0}
        for bar in range(first, last+1):
            for v in evaluator.verticals(bar-1):
                if not v.pitches or v.start_tick not in attacks:
                    continue
                groups[v.pitches] += 1
                if len(examples[v.pitches]) < 3:
                    examples[v.pitches].append({'measure':bar,'tick':str(v.start_tick)})
        return {'snapshot':self.identity,'channels':sorted(set(channels)), 'measures':[first,last],
                'count_definition':'sounding voicing at each distinct positive-duration note onset; not necessarily full chord rearticulation',
                'total_attacks':sum(groups.values()),'distinct_voicings':len(groups),
                'voicings':[{'pitches':list(p),'pitch_classes':sorted({x%12 for x in p}), 'count':n,'examples':examples[p]} for p,n in groups.most_common(12)],
                'truncated':len(groups)>12}

    def search_motive(self, first, last, channels, pitches, onset_gaps, mode='transposed'):
        scoped = self._scope(first,last,channels)
        if mode not in ('exact','transposed','rhythmic'):
            raise ValueError('Unsupported matching mode')
        if not isinstance(pitches,(list,tuple)) or not 3 <= len(pitches) <= 16 or any(type(p) is not int or not 0<=p<=127 for p in pitches):
            raise ValueError('Invalid reference pitches')
        if not isinstance(onset_gaps,(list,tuple)) or len(onset_gaps)!=len(pitches)-1 or any(type(g) is not int or g<=0 for g in onset_gaps):
            raise ValueError('Positive tick gaps required')
        left=self.mapping.measures[first-1].start_tick; right=self.mapping.measures[last-1].end_tick
        lanes=defaultdict(lambda:defaultdict(set))
        for n in scoped:
            t=int(n['start_tick'])
            if left<=t<right and int(n['duration_ticks'])>0:
                lanes[int(n['channel'])+1][t].add(int(n['pitch']))
        counts=Counter(); examples=[]; ambiguous=0
        for ch,lane in sorted(lanes.items()):
            ticks=sorted(lane)
            for i in range(len(ticks)-len(pitches)+1):
                ts=ticks[i:i+len(pitches)]
                if [b-a for a,b in zip(ts,ts[1:])]!=list(onset_gaps): continue
                # No inferred voice: skip polyphonic onset groups even for rhythmic matching.
                if any(len(lane[t])!=1 for t in ts):
                    ambiguous+=1; continue
                ps=[next(iter(lane[t])) for t in ts]
                if mode=='exact' and ps!=list(pitches): continue
                if mode=='transposed' and [p-ps[0] for p in ps]!=[p-pitches[0] for p in pitches]: continue
                counts[ch]+=1
                if len(examples)<12: examples.append({'channel':ch,'measure':self.mapping.tick_to_bar(ts[0])+1,'tick':ts[0],'pitches':ps})
        return {'snapshot':self.identity,'mode':mode,'measures':[first,last],'channels':sorted(set(channels)), 'reference_pitches':list(pitches),'onset_gaps':list(onset_gaps),'count':sum(counts.values()),'by_channel':dict(counts),'examples':examples,'examples_truncated':sum(counts.values())>len(examples),'ambiguous_windows_skipped':ambiguous,'count_definition':'overlapping consecutive single-pitch onset windows per channel; exact onset gaps; durations not compared; orchestral doublings counted separately; reference included if in scope'}

