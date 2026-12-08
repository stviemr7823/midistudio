"""Duration-aware, bounded searches for explicit reference figures."""
from collections import Counter, defaultdict
from fractions import Fraction


def search_reference(broker, reference, first, last, channels, *, mode='transposed', tolerance_percent=12, proportional=False, _on_match=None):
    """Count consecutive unambiguous onset windows, not inferred voices.

    Proportional mode uses one common scale from the first-to-last onset span.
    Tolerance is applied independently to each gap and encoded note duration.
    """
    scoped = broker._scope(first, last, channels)
    if mode not in ('exact', 'transposed', 'rhythmic', 'descending_third_shape') or type(proportional) is not bool:
        raise ValueError('Invalid matching mode')
    if type(tolerance_percent) is not int or not 0 <= tolerance_percent <= 25:
        raise ValueError('Tolerance must be an integer from 0 to 25 percent')
    if not isinstance(reference, dict) or reference.get('snapshot') != broker.identity:
        raise ValueError('Reference snapshot mismatch')
    ps, ds, gs = (reference.get(k) for k in ('pitches', 'durations', 'onset_gaps'))
    if not isinstance(ps, (list, tuple)) or not 3 <= len(ps) <= 16 or any(type(p) is not int or not 0 <= p <= 127 for p in ps):
        raise ValueError('Invalid pitches')
    for seq, size in ((ds, len(ps)), (gs, len(ps)-1)):
        if not isinstance(seq, (list, tuple)) or len(seq) != size or any(type(v) is not int or v <= 0 for v in seq):
            raise ValueError('Invalid rhythm')
    ch, tick = reference.get('channel'), reference.get('tick')
    if type(ch) is not int or not 1 <= ch <= 16 or ch == 10 or type(tick) is not int or tick < 0:
        raise ValueError('Invalid reference location')
    def third_shape(pitches, durations, gaps):
        # Short notes occupy at most their following onset interval; final
        # sounding duration is at least twice every onset interval.
        return (len(pitches) == 4 and pitches[0] == pitches[1] == pitches[2]
                and pitches[2] - pitches[3] in (3, 4)
                and all(d <= g for d, g in zip(durations[:3], gaps))
                and durations[-1] >= 2 * max(gaps)
                and max(gaps)*100 <= min(gaps)*(100+tolerance_percent))
    if mode == 'descending_third_shape' and not third_shape(ps, ds, gs):
        raise ValueError('Reference does not exhibit descending-third rhythmic shape')
    # Verify reference against actual consecutive onsets, even outside search scope.
    lanes = defaultdict(lambda: defaultdict(list))
    left = broker.mapping.measures[first-1].start_tick
    right = broker.mapping.measures[last-1].end_tick
    ref_lane = defaultdict(list)
    for n in broker.notes:
        c,t,p,d = (int(n[k]) for k in ('channel','start_tick','pitch','duration_ticks'))
        if c+1 == ch and d > 0:
            ref_lane[t].append((p,d))
    rt = sorted(t for t in ref_lane if t >= tick)[:len(ps)]
    if len(rt) != len(ps) or rt[0] != tick or [b-a for a,b in zip(rt,rt[1:])] != list(gs) or any(ref_lane[t] != [(p,d)] for t,p,d in zip(rt,ps,ds)):
        raise ValueError('Reference does not match source onset window')
    for n in scoped:
        c,t,p,d = (int(n[k]) for k in ('channel','start_tick','pitch','duration_ticks'))
        if left <= t < right and d > 0:
            lanes[c+1][t].append((p,d))
    counts = Counter(); examples = []; skipped = 0; original = False
    def fits(actual, expected, num, den):
        return all(abs(a*den-e*num)*100 <= e*num*tolerance_percent for a,e in zip(actual, expected))
    for c,lane in sorted(lanes.items()):
        ticks = sorted(lane)
        for i in range(len(ticks)-len(ps)+1):
            ts = ticks[i:i+len(ps)]
            gaps = [b-a for a,b in zip(ts,ts[1:])]
            num, den = (sum(gaps),sum(gs)) if proportional else (1,1)
            if not fits(gaps,gs,num,den):
                continue
            if any(len(lane[t]) != 1 for t in ts):
                skipped += 1; continue
            pitches, durations = zip(*(lane[t][0] for t in ts))
            if mode == 'exact' and list(pitches) != list(ps): continue
            if mode == 'transposed' and [p-pitches[0] for p in pitches] != [p-ps[0] for p in ps]: continue
            if mode == 'descending_third_shape':
                if not third_shape(pitches, durations, gaps): continue
            elif not fits(durations,ds,num,den): continue
            is_original = c == ch and ts[0] == tick
            original |= is_original
            counts[c] += 1
            if _on_match is not None:
                _on_match(c, tuple(ts), tuple(pitches), tuple(durations), is_original)
            if len(examples) < 12:
                scale = Fraction(num,den)
                examples.append(dict(channel=c, tick=ts[0], measure=broker.mapping.tick_to_bar(ts[0])+1, pitches=list(pitches), durations=list(durations), onset_gaps=gaps, scale=str(scale), original=is_original))
    count = sum(counts.values())
    return dict(snapshot=broker.identity, mode=mode, proportional=proportional, tolerance_percent=tolerance_percent, measures=[first,last], channels=sorted(set(channels)), count=count, original_included=original, recurrences_excluding_reference=count-int(original), by_channel=dict(counts), examples=examples, examples_truncated=count>len(examples), ambiguous_windows_skipped=skipped, shape_definition=('Four notes: three equal pitches then descending minor or major third; initial durations at most following gap; final duration at least twice maximum gap; gaps approximately equal and matched to reference; no inferred notation' if mode == 'descending_third_shape' else None), count_definition=('Consecutive single-note onset windows; shape criteria and reference onset gaps compared, not exact durations; overlapping matches and doublings counted separately; not inferred voices or thematic significance' if mode == 'descending_third_shape' else 'Consecutive single-note onset windows; overlapping matches and orchestral doublings counted separately; encoded durations and onset gaps compared; all onsets must be in scope, durations may extend beyond it; not inferred voices or thematic significance'))
