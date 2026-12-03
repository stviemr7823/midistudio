"""Compact theory evidence and deterministic reporting.

Derived from the verified MS37.5a reporting experiment.
No filesystem dependency; musical presentation qualifications are provisional.
"""

from bisect import bisect_right
from collections import Counter, defaultdict
from fractions import Fraction

PATTERN_LIMIT = 12
OCCURRENCE_LIMIT = 8

REPRESENTATION = "recurrence-relative_melodic_combined-8"
REPORT_VERSION = "compact-theory-v4"
PRESENTATION_VERSION = "mq01.5"

def tick(value):

    if isinstance(value,dict):
        return Fraction(*value["$fraction"])

    return Fraction(value)

def pitch_name(pitch):

    names = (
        "C","C#","D","Eb","E","F",
        "F#","G","Ab","A","Bb","B",
    )

    return names[pitch % 12] + str(pitch//12-1)

def tonal_candidates(interpretation,limit=3):

    return [
        {
            "tonic":row["tonic"],
            "mode":row["mode"],
            "correlation":row["correlation"],
        }
        for row in interpretation["candidates"][:limit]
    ]

def tonal_label(candidate):

    return (
        candidate["tonic"].replace("-","b")
        + " " + candidate["mode"]
    )

def instrument(channels,channel):

    row = channels.get(str(channel),{})

    return (
        row.get("gm_name")
        or f"Channel {channel+1}"
    )

def format_instruments(counts,channels,limit=3):

    ordered = sorted(
        counts.items(),
        key=lambda item:(-item[1],int(item[0])),
    )

    return ", ".join(
        f"{instrument(channels,int(ch))} "
        f"(ch. {int(ch)+1})"
        for ch,count in ordered[:limit]
        if count
    ) or "none"

def compact_recurrence(data,starts,measure_count):

    """Select representative evidence, not musical themes."""

    groups = data["groups"]

    eligible = [
        (index,group)
        for index,group in enumerate(groups)
        if not group["low_information"]
        and group["independent_count"]>=2
    ]

    ranked = sorted(
        eligible,
        key=lambda item:(
            -len({
                row["channel"]
                for row in item[1]["occurrences"]
            }),
            -item[1]["independent_count"],
            -len(item[1]["occurrences"]),
            item[0],
        ),
    )

    selected = []
    occupied = set()

    for index,group in ranked:

        occurrences = sorted(
            group["occurrences"],
            key=lambda row:(
                row["start_tick"],
                row["channel"],
                row["offset"],
            ),
        )

        first = occurrences[0]

        first_measure = min(
            measure_count,
            bisect_right(starts,tick(first["start_tick"])),
        )

        # Modest presentation deduplication.
        # Do not fill the report with neighboring
        # windows from the same opening figure.

        key = (
            first["channel"],
            first_measure,
        )

        if key in occupied:
            continue

        occupied.add(key)

        # First retain one example per participating
        # channel, then distribute remaining examples
        # through the chronological occurrence list.

        examples = []
        seen = set()
        represented_channels = set()

        def admit(row):

            identity = (
                row["sequence"],
                row["offset"],
            )

            if (
                identity in seen
                or len(examples)>=OCCURRENCE_LIMIT
            ):
                return

            seen.add(identity)
            examples.append(row)

        admit(first)

        for row in occurrences:

            channel = row["channel"]

            if channel not in represented_channels:

                admit(row)
                represented_channels.add(channel)

        if len(occurrences)>1:

            for i in range(OCCURRENCE_LIMIT):

                position = round(
                    i*(len(occurrences)-1)
                    / max(1,OCCURRENCE_LIMIT-1)
                )

                admit(occurrences[position])

        for row in occurrences:

            if len(examples)>=OCCURRENCE_LIMIT:
                break

            admit(row)

        examples.sort(
            key=lambda row:(
                row["start_tick"],
                row["channel"],
            )
        )

        locations = []

        for row in examples:

            measure = min(
                measure_count,
                bisect_right(
                    starts,tick(row["start_tick"])
                ),
            )

            locations.append({
                "measure":measure,
                "native":row,
            })

        selected.append({
            "pattern_id":f"R{len(selected)+1:02d}",
            "native_group_index":index,
            "signature":group["signature"],
            "occurrence_count":len(occurrences),
            "independent_count":group["independent_count"],
            "channels":sorted({
                row["channel"]
                for row in occurrences
            }),
            "examples":locations,
            "examples_complete":(
                len(examples)==len(occurrences)
            ),
        })

        if len(selected)>=PATTERN_LIMIT:
            break

    return {
        "representation":data["representation"],
        "length":data["length"],
        "positions":data["positions"],
        "distinct_signatures":data["distinct_signatures"],
        "repeated_groups":len(groups),
        "eligible_groups":len(eligible),
        "total_occurrences":sum(
            len(group["occurrences"])
            for group in groups
        ),
        "selection_policy":{
            "pattern_limit":PATTERN_LIMIT,
            "occurrence_limit":OCCURRENCE_LIMIT,
            "ranking":(
                "channel breadth, independent count, "
                "occurrence count"
            ),
            "deduplication":(
                "first occurrence channel and measure"
            ),
        },
        "selected_patterns":selected,
    }

def build_compact_theory(name, load):
    """Build compact evidence from normalized native records."""

    composition = load("composition")
    measures = load("measures")
    chronology = load("melodic-chronology")
    global_tonality = load("global-tonality")
    tonal_windows = load("tonal-windows")
    extraction = load("monophonic-extraction")
    notes = load("source-notes")

    measure_count = len(measures)
    channels = composition["channels"]

    assert measure_count==len(chronology)
    assert measure_count==composition["measure_count"]

    starts = [
        tick(row["start_tick"])
        for row in measures
    ]

    recurrence = compact_recurrence(
        load(REPRESENTATION),
        starts,
        measure_count,
    )

    fields = notes["fields"]
    rows = notes["rows"]

    pitch_col = fields.index("pitch")
    channel_col = fields.index("channel")
    bar_col = fields.index("bar")

    # Use original notes to describe observed onset
    # pitch ranges and instrumental participation.

    by_measure = [
        {
            "all_attacks":0,
            "pitched_attacks":0,
            "pitch_min":None,
            "pitch_max":None,
            "channel_attacks":Counter(),
        }
        for _ in measures
    ]

    for row in rows:

        bar = row[bar_col]
        channel = row[channel_col]

        assert 0<=bar<measure_count

        entry = by_measure[bar]
        entry["all_attacks"]+=1

        entry["channel_attacks"][channel]+=1

        if channel==9:
            continue

        pitch = row[pitch_col]

        entry["pitched_attacks"]+=1

        entry["pitch_min"] = (
            pitch if entry["pitch_min"] is None
            else min(entry["pitch_min"],pitch)
        )

        entry["pitch_max"] = (
            pitch if entry["pitch_max"] is None
            else max(entry["pitch_max"],pitch)
        )

    compact_measures = []

    for index,(measure,melody,activity) in enumerate(
        zip(measures,chronology,by_measure,strict=True),
        1,
    ):

        assert melody["measure"]==index

        assert (
            activity["pitched_attacks"]
            == melody["pitched_note_onsets"]
        )

        compact_measures.append({
            "measure":index,
            "start_tick":measure["start_tick"],
            "end_tick":measure["end_tick"],
            "meter":[
                measure["numerator"],
                measure["denominator"],
            ],
            "partial":measure["partial"],
            "all_attacks":activity["all_attacks"],
            "pitched_attacks":activity["pitched_attacks"],
            "pitch_min":activity["pitch_min"],
            "pitch_max":activity["pitch_max"],
            "channel_attacks":{
                str(ch):count
                for ch,count in
                activity["channel_attacks"].items()
            },
            "melody":melody,
        })

    assert sum(
        row["all_attacks"]
        for row in compact_measures
    )==composition["total_notes"]

    compact_tonality = [
        {
            "start_measure":row["start_bar_1"],
            "end_measure":row["end_bar_1"],
            "status":row["interpretation"]["status"],
            "candidates":tonal_candidates(
                row["interpretation"]
            ),
        }
        for row in tonal_windows
    ]

    pitched = sum(
        row["pitched_attacks"]
        for row in compact_measures
    )

    retained = sum(
        row["melody"]["retained_monophonic_onsets"]
        for row in compact_measures
    )

    evidence = {
        "format":REPORT_VERSION,
        "source":{
            "midi_sha256":composition["midi_sha256"],
            "source_name":name+".mid",
            "ticks_per_beat":composition["ticks_per_beat"],
            "duration_seconds":composition["duration_seconds"],
            "measure_count":measure_count,
            "total_notes":composition["total_notes"],
        },
        "chronology":{
            "tempo_map":composition["tempo_map"],
            "time_signatures":composition["time_signatures"],
            "key_signatures":composition["key_signatures"],
        },
        "channels":channels,
        "global_tonality":{
            "status":global_tonality["status"],
            "candidates":tonal_candidates(
                global_tonality
            ),
        },
        "tonal_windows":compact_tonality,
        "melodic_coverage":{
            "pitched_notes":pitched,
            "retained_notes":retained,
            "channels":extraction["channels"],
        },
        "measure_evidence":compact_measures,
        "recurrence":recurrence,
        "extraction_errors":composition["extraction_errors"],
        "limitations":[
            "Monophonic extraction excludes overlapping notes.",
            "Recurrence patterns are not identified themes.",
            "Tonal candidates are not confirmed modulations.",
            "The report uses analytical windows, not formal sections.",
            "Detailed source events remain reproducible from MIDI.",
        ],
    }

    return evidence


def boundary_regions(boundaries):
    """Group adjacent candidate locations for presentation only."""

    regions = []

    for row in sorted(boundaries, key=lambda r: r["bar_1"]):
        bar = row["bar_1"]

        if regions and bar <= regions[-1]["end"] + 1:
            region = regions[-1]
            region["end"] = max(region["end"], bar)
            region["members"].append(row)
        else:
            regions.append({
                "start": bar,
                "end": bar,
                "members": [row],
            })

    for region in regions:
        region["families"] = sorted({
            family
            for row in region["members"]
            for family in row["families"]
        })

    return regions


def summarize_tempo(
    tempo_map,
    measures,
    ppqn,
    departure_fraction=0.15,
    minimum_quarters=4,
    maximum_examples=6,
):
    """Summarize complete tempo chronology, not perceived pulse."""

    if not tempo_map or not measures:
        return None

    if ppqn <= 0:
        raise ValueError("Invalid PPQN")

    start = tick(measures[0]["start_tick"])
    end = tick(measures[-1]["end_tick"])

    starts = [
        tick(row["start_tick"])
        for row in measures
    ]

    # Last indication at a shared tick takes precedence.
    points = {}

    for row in tempo_map:
        bpm = float(row["bpm"])

        if bpm <= 0:
            raise ValueError("Invalid tempo")

        points[tick(row["tick"])] = bpm

    ordered = sorted(points.items())

    if ordered[0][0] > start:
        return None

    segments = []

    for i, (a, bpm) in enumerate(ordered):
        b = (
            ordered[i + 1][0]
            if i + 1 < len(ordered)
            else end
        )

        a = max(a, start)
        b = min(b, end)

        if b <= a:
            continue

        if (
            segments
            and segments[-1]["end"] == a
            and segments[-1]["bpm"] == bpm
        ):
            segments[-1]["end"] = b
        else:
            segments.append({
                "start": a,
                "end": b,
                "bpm": bpm,
            })

    if not segments:
        return None

    total = sum(
        row["end"] - row["start"]
        for row in segments
    )

    if total != end - start:
        raise ValueError("Incomplete tempo coverage")

    weights = Counter()

    for row in segments:
        weights[row["bpm"]] += row["end"] - row["start"]

    cumulative = Fraction(0)

    for bpm, weight in sorted(weights.items()):
        cumulative += weight
        if cumulative * 2 >= total:
            prevailing = bpm
            break

    # Merge contiguous departures in the same direction,
    # even when their individual tempo values differ.
    departures = []

    for row in segments:
        relative = row["bpm"] / prevailing - 1

        if abs(relative) < departure_fraction:
            continue

        direction = "faster" if relative > 0 else "slower"

        if (
            departures
            and departures[-1]["direction"] == direction
            and departures[-1]["end"] == row["start"]
        ):
            group = departures[-1]
            group["end"] = row["end"]
            group["minimum"] = min(
                group["minimum"], row["bpm"]
            )
            group["maximum"] = max(
                group["maximum"], row["bpm"]
            )
        else:
            departures.append({
                "start": row["start"],
                "end": row["end"],
                "minimum": row["bpm"],
                "maximum": row["bpm"],
                "direction": direction,
            })

    eligible = []

    for group in departures:
        duration = group["end"] - group["start"]

        if duration < minimum_quarters * ppqn:
            continue

        group["start_measure"] = min(
            len(starts),
            bisect_right(starts, group["start"]),
        )

        # Half-open ending: a departure ending at a barline
        # does not occupy the following measure.
        group["end_measure"] = min(
            len(starts),
            bisect_right(starts, group["end"])
            - int(group["end"] in starts),
        )

        group["duration_quarters"] = duration / ppqn
        eligible.append(group)

    selected = sorted(
        eligible,
        key=lambda r: (
            -(r["end"] - r["start"]),
            r["start"],
        ),
    )[:maximum_examples]

    selected.sort(key=lambda r: r["start"])

    return {
        "prevailing": prevailing,
        "minimum": min(weights),
        "maximum": max(weights),
        "distinct_tempos": len(weights),
        "departure_count": len(eligible),
        "departures": selected,
    }


def measure_label(first, last):
    if first == last:
        return f"m. {first}"
    return f"mm. {first}–{last}"



def musical_tempo(rate, meters):
    # The beat is not necessarily the quarter note. Use a nominal
    # half-note pulse for alla breve; abstain for ambiguous meter.
    if not meters or rate <= 0:
        return ""
    if all(d == 4 and n in (2, 3, 4) for n, d in meters):
        beat, bpm = "quarter-note", float(rate)
    elif meters == [(2, 2)]:
        beat, bpm = "half-note", float(rate) / 2
    else:
        return ""
    # Local editorial convention, not recovered score markings.
    bands = [(40, "Grave"), (60, "Largo"), (76, "Adagio"),
             (108, "Andante"), (120, "Moderato"),
             (156, "Allegro"), (176, "Vivace")]
    term = next((label for upper, label in bands if bpm < upper), "Presto")
    return f"{term}-range ({beat} pulse {bpm:.1f} BPM; suggested terminology)"


def melodic_term(melody, notes):
    count = melody.get("interval_count", 0) or 0
    participating = melody.get("participating_note_count", 0) or 0
    if not notes or participating / notes < 0.25 or count < 8:
        return "insufficient melodic evidence for characterization"
    for field, label in (("stepwise_count", "predominantly conjunct"),
                         ("leap_count", "predominantly disjunct"),
                         ("repeated_count", "predominantly repeated notes")):
        if melody.get(field, 0) / count >= 0.60:
            return label
    return "mixed melodic motion"


def musical_chord(row):
    label = row["label"]
    pcs = set(row.get("structure") or [])
    if not pcs:
        return label
    # Familiar named chords need no elementary theory gloss.
    if "collection" not in label.lower():
        return label
    if len(pcs) >= 6 and any((a-b) % 12 in (1, 6, 11) for a in pcs for b in pcs):
        return f"{label} (dissonant sonority)"
    return label


def musical_characteristics(evidence):
    # Presentation of retained evidence only, not new analysis.
    out = []
    channels = [c for c in evidence["channels"].values()
                if not c.get("is_percussion") and c.get("note_count", 0)]
    overlaps = []
    velocities = []
    for c in channels:
        a = c.get("activity", {})
        active = a.get("active_ticks", 0)
        if active and a.get("polyphonic_ticks", 0) / active >= 0.25:
            overlaps.append(c)
        v = c.get("avg_velocity")
        if isinstance(v, (int, float)) and 1 <= v <= 127:
            velocities.append(v)
    if overlaps:
        out.append("Texture: substantial overlapping pitched notes in "
                   f"{len(overlaps)} of {len(channels)} pitched MIDI channels "
                   "(at least 25% of each qualifying channel's active duration); "
                   "independent voices are not established by overlap alone.")
    if velocities:
        out.append(f"Dynamics evidence: channel mean MIDI velocities "
                   f"{min(velocities):.1f}–{max(velocities):.1f} (of 127); "
                   "not acoustic loudness or score dynamic markings.")
    patterns = evidence["recurrence"]["selected_patterns"]
    for p in patterns:
        rows = [x["native"] for x in p["examples"]]
        if any(a["channel"] != b["channel"] and
               tick(a["end_tick"]) <= tick(b["start_tick"])
               for a in rows for b in rows):
            out.append("Possible imitative writing: successive cross-channel "
                       f"appearances of figure {p['pattern_id']}; "
                       "thematic identity and contrapuntal function remain unconfirmed.")
            break
    candidates = evidence["global_tonality"]["candidates"]
    windows = evidence.get("additional_theory", {}).get("harmonic_passages", [])
    chords = [c for w in windows for c in w["representative_chords"]]
    if candidates and chords:
        lead = candidates[0]
        last = max(chords, key=lambda c: tick(c["end_tick"]))
        tonic = tonal_label(lead).rsplit(" ", 1)[0]
        names = {"C":0,"C#":1,"Db":1,"D":2,"D#":3,"Eb":3,
                 "E":4,"F":5,"F#":6,"Gb":6,"G":7,"G#":8,
                 "Ab":8,"A":9,"A#":10,"Bb":10,"B":11}
        root = names.get(tonic)
        if (lead["mode"] == "minor" and root is not None and
            last["measure"] == evidence["source"]["measure_count"] and
            last.get("root_pc") == root and set(last.get("structure", [])) == {0,4,7}):
            out.append(f"Possible Picardy third: {last['label']} at m. {last['measure']}, "
                       "against the leading minor tonal candidate; "
                       "based on representative closing harmony, not a verified final cadence.")
    return out


def render_theory_report(evidence):

    name = evidence["source"]["source_name"]
    composition = {
        "duration_seconds":
            evidence["source"]["duration_seconds"],
        "tempo_map":
            evidence["chronology"]["tempo_map"],
        "extraction_errors":
            evidence["extraction_errors"],
    }

    measure_count = evidence["source"]["measure_count"]
    channels = evidence["channels"]
    compact_measures = evidence["measure_evidence"]
    compact_tonality = evidence["tonal_windows"]
    recurrence = evidence["recurrence"]

    pitched = evidence["melodic_coverage"]["pitched_notes"]
    retained = evidence["melodic_coverage"]["retained_notes"]

    lines = [
        f"# Theory report — {name}",
        "",
        "## Composition overview",
        "",
        (
            f"{measure_count} measures; "
            f"{composition['duration_seconds']/60:.1f} minutes; "
            f"{evidence['source']['total_notes']:,} notes."
        ),
    ]

    global_candidates = (
        evidence["global_tonality"]["candidates"]
    )

    if global_candidates:

        lines.append(
            "Leading global tonal candidate: "
            + tonal_label(global_candidates[0])
            + ". Other candidates: "
            + ", ".join(
                tonal_label(c)
                for c in global_candidates[1:]
            )
            + "."
        )

    tempo = summarize_tempo(
        composition["tempo_map"],
        compact_measures,
        evidence["source"]["ticks_per_beat"],
    )

    if tempo:
        lines.append(
            f"Prevailing tempo: {tempo['prevailing']:.1f} "
            "quarter notes/minute "
            "(score-duration-weighted median); "
            f"observed range {tempo['minimum']:.1f}–"
            f"{tempo['maximum']:.1f}."
        )

    meters = sorted({
        tuple(row["meter"])
        for row in compact_measures
    })

    lines.append(
        "Meters: "
        + ", ".join(
            f"{a}/{b}" for a,b in meters
        )
        + "."
    )

    if tempo:
        terminology = musical_tempo(tempo["prevailing"], meters)
        if terminology:
            lines.append("Musical tempo: " + terminology + ".")

    qualifications = musical_characteristics(evidence)
    if qualifications:
        lines.extend(["", "## Musical characteristics", "", *qualifications])
    lines.extend([
        "",
        "## Instrumentation and melodic characteristics",
        "",
    ])

    for key,channel in sorted(
        channels.items(),
        key=lambda item:int(item[0]),
    ):

        if not channel["note_count"]:
            continue

        text = (
            f"- Channel {int(key)+1}: "
            f"{channel['gm_name']}; "
            f"{channel['note_count']:,} notes"
        )

        if not channel["is_percussion"]:

            text += (
                f"; range "
                f"{pitch_name(channel['pitch_min'])}–"
                f"{pitch_name(channel['pitch_max'])}"
            )

            melody = channel.get("melodic") or {}

            count = melody.get("interval_count") or 0

            term = melodic_term(melody, channel["note_count"])
            text += "; " + term
            if count:
                step = melody.get("stepwise_count",0)
                repeat = melody.get("repeated_count",0)
                leap = melody.get("leap_count",0)
                detail = (f"{step/count:.0%} stepwise, "
                          f"{repeat/count:.0%} repetitions, "
                          f"{leap/count:.0%} leaps")
                if term.startswith("insufficient"):
                    text += f" (limited sample: {detail})"
                else:
                    text += f" ({detail})"

        lines.append(text+".")

    lines.extend([
        "",
        (
            f"Conservative melodic extraction retains "
            f"{retained:,} of {pitched:,} pitched notes "
            f"({retained/pitched:.0%}). "
            "This describes available melodic evidence, "
            "not principal-melody coverage."
        ) if pitched else "No pitched notes.",
        "",
        "## Chronological musical account",
        "",
        (
            "The following subdivisions are reporting "
            "windows, not established formal sections."
        ),
        "",
    ])

    # Use wider report windows for extended movements.
    # Retained evidence remains at measure resolution.

    width = (
        16 if measure_count<=200
        else 32 if measure_count<=500
        else 64
    )

    report_ranges = []

    for offset in range(0,measure_count,width):

        portion = compact_measures[offset:offset+width]

        first = portion[0]["measure"]
        last = portion[-1]["measure"]

        report_ranges.append([first,last])

        attacks = sum(
            row["all_attacks"]
            for row in portion
        )

        pitched_count = sum(
            row["pitched_attacks"]
            for row in portion
        )

        melodic_count = sum(
            row["melody"]["retained_monophonic_onsets"]
            for row in portion
        )

        active = Counter()
        melodic_activity = Counter()
        intervals = Counter()

        for row in portion:

            active.update(row["channel_attacks"])

            melodic_activity.update(
                row["melody"]["monophonic_channel_attacks"]
            )

            intervals.update(
                row["melody"]["signed_interval_counts"]
            )

        local_keys = []

        for window in compact_tonality:

            if (
                window["start_measure"]>last
                or window["end_measure"]<first
                or not window["candidates"]
            ):
                continue

            label = tonal_label(window["candidates"][0]) + (" (uncertain)" if window["status"] != "qualified" else "")

            # Consolidate consecutive equal labels.

            if not local_keys or local_keys[-1]!=label:
                local_keys.append(label)

        if len(local_keys)>6:

            key_text = (
                " → ".join(local_keys[:3])
                + " … "
                + " → ".join(local_keys[-2:])
                + " (abridged)"
            )

        else:

            key_text = (
                " → ".join(local_keys)
                or "No local candidate"
            )

        lines.extend([
            f"### Measures {first}–{last}",
            "",
            f"Tonal candidates in chronological order: {key_text}.",
            (
                f"Musical activity (note density): {attacks/len(portion):.1f} "
                "note attacks per measure; "
                f"{len(active)} active MIDI channels. "
                "Most active by note count: "
                + format_instruments(active,channels)
                + "."
            ),
        ])

        if melodic_count:

            lines.append(
                "Measured melodic activity is most "
                "represented in "
                + format_instruments(
                    melodic_activity,channels
                )
                + "."
            )

            ascending = sum(
                n for interval,n in intervals.items()
                if int(interval)>0
            )

            descending = sum(
                n for interval,n in intervals.items()
                if int(interval)<0
            )

            repeated = intervals.get("0",0)

            total = ascending+descending+repeated

            if total:

                lines.append(
                    f"Measured melodic motion: "
                    f"{ascending/total:.0%} ascending, "
                    f"{descending/total:.0%} descending, "
                    f"{repeated/total:.0%} repeated."
                )

        elif pitched_count:

            lines.append(
                "Pitched activity is present, but "
                "monophonic melodic extraction provides "
                "no retained attacks in this passage."
            )

        extra = evidence.get("additional_theory", {})

        harmonic = extra.get("harmonic_passages", [])

        for item in harmonic:

            if item["start_measure"] != first:
                continue

            if item["representative_chords"]:

                descriptions = [
                    f"m. {chord['measure']}: {musical_chord(chord)}"
                    for chord in item["representative_chords"]
                ]

                lines.append(
                    "Representative chordal observations "
                    "(abridged): "
                    + "; ".join(descriptions)
                    + "."
                )

            lines.append(
                "Chord classification covers "
                f"{item['classified_duration_share']:.0%} "
                "of the passage duration."
            )

        rhythm = [
            item for item in extra.get("rhythmic_passages", [])
            if item["start"] <= last and item["end"] >= first
        ]

        for item in rhythm[:3]:

            lines.append(
                f"Rhythmic contrast, m. {item['start']}–"
                f"{item['end']}: "
                + ", ".join(
                    key.replace("_", " ")
                    for key in sorted(item["features"])
                )
                + " differs from comparison passages."
            )

        # Report recurrence examples by location.
        # Absence of a retained example does not
        # imply absence of recurring material.

        related = []

        for pattern in recurrence["selected_patterns"]:

            if any(
                first<=row["measure"]<=last
                for row in pattern["examples"]
            ):

                related.append(pattern["pattern_id"])

        if related:

            lines.append(
                "Selected recurrence references: "
                + ", ".join(related)
                + "."
            )

        lines.append("")

    lines.extend([
        "## Representative recurring figures",
        "",
        (
            "Eight-note patterns preserving relative pitch, "
            "onset and duration relationships. These are "
            "selected recurring figures, not identified themes."
        ),
        "",
    ])

    for pattern in recurrence["selected_patterns"]:

        locations = []

        for example in pattern["examples"]:

            native = example["native"]

            locations.append(
                f"m. {example['measure']} "
                f"({instrument(channels,native['channel'])})"
            )

        lines.append(
            f"- **{pattern['pattern_id']}**: "
            f"{pattern['occurrence_count']} occurrences, "
            f"{pattern['independent_count']} independent "
            "occurrences according to the existing index; "
            f"{len(pattern['channels'])} participating channels. "
            "Examples: "+ "; ".join(locations)+"."
        )

    extra = evidence.get("additional_theory", {})

    lines.extend(["", "## Additional theory observations", ""])

    for item in extra.get("harmonic_recurrence", []):

        locations = ", ".join(
            f"m. {bar}" for bar in item["example_measures"]
        )

        lines.append(
            "- Recurring chordal progression: "
            + " → ".join(item["chords"])
            + f"; examples at {locations}. "
            "Matched root, collection and duration relationships; "
            "not an established functional analysis."
        )

    for region in boundary_regions(
        extra.get("structural_boundaries", [])
    ):
        location = measure_label(
            region["start"], region["end"]
        )

        if region["start"] == region["end"]:
            description = "Candidate structural boundary"
        else:
            description = "Region of structural boundary candidates"

        lines.append(
            f"- {description}, {location}: "
            + ", ".join(region["families"])
            + f"; {len(region['members'])} "
            + ("observation." if len(region["members"]) == 1
               else "observations.")
        )

    structural = extra.get("structural_recurrence")

    if structural is not None:
        lines.extend([
            "",
            "### Recurring musical passages",
            "",
        ])

        if not structural["available"]:
            lines.append(
                "Structural recurrence analysis unavailable: "
                + structural["reason"] + "."
            )

        else:
            relationships = structural["relationships"]

            lines.append(
                "These relationships combine timed melodic "
                "and pitch-collection recurrence. They are "
                "not established themes or formal sections."
            )

            lines.append("")

            if not relationships:
                lines.append(
                    "No passage relationships met the "
                    "current selection policy."
                )

            for item in relationships[
                :structural["policy"]["report_limit"]
            ]:

                source = measure_label(
                    item["source_start_measure"],
                    item["source_end_measure"],
                )

                target = measure_label(
                    item["target_start_measure"],
                    item["target_end_measure"],
                )

                shift = item["pitch_class_shift"]

                pitch = (
                    "pitch-class displacement unavailable"
                    if shift is None
                    else "same pitch classes under recurrence signature"
                    if shift == 0
                    else f"pitch-class displacement +{shift} semitones (modulo 12)"
                )

                quarters = float(
                    Fraction(item["duration_quarters"])
                )

                lines.append(
                    f"- {source} corresponds to {target}; "
                    f"{quarters:.1f} quarter-note durations; "
                    f"starting measures separated by "
                    f"{item['start_measure_displacement']}; "
                    f"{pitch}."
                )

                for pair in item["boundary_examples"]:
                    lines.append(
                        f"  - Corresponding internal boundary "
                        f"candidates at mm. "
                        f"{pair['source_measure']} and "
                        f"{pair['target_measure']}: "
                        + ", ".join(pair["families"])
                        + "."
                    )

            lines.append("")

            shown = min(
                len(relationships),
                structural["policy"]["report_limit"],
            )

            lines.append(
                f"{shown} of {len(relationships)} retained "
                "passage relationships shown; "
                f"{structural['eligible']} eligible "
                "distinct interval candidates discovered."
            )

            if not all(
                item["complete"]
                for item in structural["accounting"].values()
            ):
                lines.append(
                    "Recurrence discovery was limited by "
                    "the pair examination budget."
                )

    if tempo and tempo["departure_count"]:
        lines.extend([
            "",
            "### Sustained changes of tempo",
            "",
            (
                "Representative departures of at least 15% "
                "from the prevailing quarter-note rate, "
                "sustained for at least four quarter notes."
            ),
            "",
        ])

        for item in tempo["departures"]:
            location = measure_label(
                item["start_measure"],
                item["end_measure"],
            )

            rate = (
                f"{item['minimum']:.1f}"
                if item["minimum"] == item["maximum"]
                else f"{item['minimum']:.1f}–{item['maximum']:.1f}"
            )

            lines.append(
                f"- {location}: {rate} quarter notes/minute "
                f"({item['direction']}); "
                f"{float(item['duration_quarters']):.1f} "
                "quarter-note durations."
            )

        lines.append(
            f"{len(tempo['departures'])} of "
            f"{tempo['departure_count']} qualifying "
            "departures shown."
        )

    diagnostics = extra.get("playability", {})

    if diagnostics:

        lines.extend([
            "",
            "## Instrumental considerations",
            "",
            "These are profile-based advisory findings, "
            "not established compositional errors.",
            "",
        ])

        for item in diagnostics.get("examples", []):

            lines.append(
                f"- {item['severity']}, "
                f"m. {item['bar_start']}–{item['bar_end']}: "
                + item["summary"]
            )

        lines.append(
            f"{diagnostics['count']} consolidated findings; "
            "representative examples shown."
        )

    lines.extend([
        "",
        "## Analytical limitations",
        "",
        *[
            "- "+item
            for item in evidence["limitations"]
        ],
    ])

    if composition["extraction_errors"]:

        lines.append(
            f"- MIDI extraction recorded "
            f"{len(composition['extraction_errors'])} "
            "anomalies; consult detailed evidence."
        )

    report = "\n".join(lines)+"\n"

    return report


def recover_report_evidence(records_iter):
    groups = defaultdict(list)
    records = {}
    for record in records_iter:
        rid, cat, p = record.record_id, record.category, record.payload
        groups[cat].append(p)
        records[rid] = p
    e = dict(records['overview'])
    e['channels'] = {r.split(':')[1]:p for r,p in records.items() if r.startswith('channel:')}
    e['measure_evidence'] = groups['measure']
    e['tonal_windows'] = groups['tonality']
    e['recurrence'] = {**records['recurrence-summary'], 'selected_patterns':groups['recurring-figure']}
    extra = dict(records['additional-summary'])
    extra.update(harmonic_passages=groups['harmony'], rhythmic_passages=groups['rhythmic-contrast'], structural_boundaries=groups['structural-boundary'])
    if 'structural-recurrence-summary' in records:
        extra['structural_recurrence'] = {**records['structural-recurrence-summary'], 'relationships':[{k:v for k,v in p.items() if k != 'indexed_side'} for p in groups['structural-recurrence'] if p['indexed_side']=='source']}
    findings = groups['playability']
    ranked = sorted(findings, key=lambda p:({'error':0,'warning':1,'info':2}.get(p['severity'],9),p['bar_start'],p['channel']))
    extra['playability'] = {'count':len(findings), 'examples':ranked[:12]}
    e['additional_theory'] = extra
    return e
