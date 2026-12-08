"""Conservative consolidation of duration-aware motive matches."""
from collections import Counter
from .motives import search_reference


def qualify_recurrence(broker, reference, first, last, channels, **options):
    """Greedy earliest non-overlapping note windows per channel.

    Collective statements require identical onset vectors and duration vectors,
    and pitches differing by one constant multiple of twelve semitones.
    No inferred voices, near-simultaneous grouping or port reconstruction.
    """
    last_used = {}
    independent = Counter()
    groups = {}
    def accept(channel, ticks, pitches, durations, original):
        if ticks[0] <= last_used.get(channel, -1):
            return
        last_used[channel] = ticks[-1]
        independent[channel] += 1
        key = (ticks, pitches[0] % 12, tuple(p-pitches[0] for p in pitches), durations)
        group = groups.setdefault(key, {'channels': [], 'contains_reference': False})
        group['channels'].append(channel)
        group['contains_reference'] |= original
    result = search_reference(broker, reference, first, last, channels, _on_match=accept, **options)
    count = sum(independent.values())
    examples = []
    for (ticks, pc, intervals, durations), group in sorted(groups.items())[:12]:
        examples.append(dict(tick=ticks[0], measure=broker.mapping.tick_to_bar(ticks[0])+1,
                             channels=sorted(group['channels']), pitch_class=pc,
                             intervals=list(intervals), contains_reference=group['contains_reference']))
    reference_group = any(g['contains_reference'] for g in groups.values())
    result.update(raw_occurrences=result['count'], independent_occurrences=count,
                  independent_by_channel=dict(independent), overlapping_windows_removed=result['count']-count,
                  collective_statements=len(groups), collective_reference_included=reference_group,
                  collective_recurrences_excluding_reference=len(groups)-int(reference_group),
                  collective_examples=examples, collective_examples_truncated=len(groups)>len(examples),
                  consolidation_definition='Earliest non-overlapping source onset windows per channel; collective grouping requires exact onset and duration vectors and constant octave displacement; near-synchronous parts and different pitch patterns remain separate. Counts describe encoded channels, not reconstructed voices.')
    return result
