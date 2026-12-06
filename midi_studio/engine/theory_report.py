"""Compact theory evidence and deterministic reporting.

Derived from the verified MS37.5a reporting experiment.
No filesystem dependency; musical presentation qualifications are provisional.
"""

from bisect import bisect_right
from collections import Counter, defaultdict
from fractions import Fraction

from midi_studio.score.musical_terminology import (
    meter_description, note_value, tempo_description,
)

PATTERN_LIMIT = 12
OCCURRENCE_LIMIT = 8

REPRESENTATION = "recurrence-relative_melodic_combined-8"
REPORT_VERSION = "compact-theory-v4"
PRESENTATION_VERSION = "da04.4"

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
    if not meters or rate <= 0:
        return ""
    description = tempo_description(rate, meters)
    if description is None:
        return ""
    beat = note_value(description["beat_quarters"], 1)
    if beat is None:
        return ""
    return (f"{description['designation']}-range "
            f"({beat} = {description['beat_bpm']:.1f}; approximate designation)")


def musical_meter(n, d):
    kind = meter_description(n, d)
    return f"{kind} meter ({n}/{d})" if kind else f"{n}/{d} (grouping unspecified)"


def musical_duration(quarters):
    if quarters > 0:
        label = note_value(Fraction(str(quarters)), 1, relative_tolerance=0.05)
        if label:
            return label + " in length"
    return f"{quarters:.2f} quarter-note units (no clear conventional value)"


RHYTHMIC_CONTRAST_TERMS = {
    "attacks_per_beat": "frequency of note attacks",
    "distinct_positions_per_beat": "frequency of rhythmic onsets",
    "offbeat_share": "offbeat activity",
    "mean_sounding_notes": "fullness of sounding texture",
    "grid_entropy": "variety of rhythmic placements",
}


def rhythmic_contrast_description(features):
    return ", ".join(RHYTHMIC_CONTRAST_TERMS.get(key, key.replace("_", " "))
                     for key in sorted(features))


def melodic_motion(stepwise, repeated, leaps):
    """Describe qualified relative frequencies, not inferred voice leading."""
    for share, label in ((stepwise, "predominantly conjunct motion"),
                         (leaps, "predominantly disjunct motion"),
                         (repeated, "predominantly repeated-note motion")):
        if share >= 0.60:
            return label
    return "mixed stepwise, repeated-note and leaping motion"


def melodic_direction(ascending, descending, repeated):
    total = ascending + descending + repeated
    if total < 8:
        return "too few melodic intervals to characterize direction"
    for count, label in ((ascending, "predominantly ascending motion"),
                         (descending, "predominantly descending motion"),
                         (repeated, "predominantly repeated-note motion")):
        if count / total >= 0.60:
            return label
    return "mixed melodic directions"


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
        inversion = row.get("inversion")
        bass = row.get("bass_pc")

        terms = {
            0: "root position",
            1: "first inversion",
            2: "second inversion",
            3: "third inversion",
        }

        names = (
            "C", "C-sharp", "D", "E-flat",
            "E", "F", "F-sharp", "G",
            "A-flat", "A", "B-flat", "B",
        )

        if (
            type(inversion) is int
            and inversion in terms
            and type(bass) is int
            and 0 <= bass < 12
        ):
            return (
                f"{label} ({terms[inversion]}, "
                f"{names[bass]} in bass)"
            )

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
        out.append("Texture: overlapping-note writing in "
                   f"{len(overlaps)} of {len(channels)} instrumental channels; "
                   "independent voices are not established by overlap alone.")
    if velocities:
        out.append(f"Dynamics evidence: average note-attack strengths across instruments "
                   f"(MIDI velocity {min(velocities):.1f}–{max(velocities):.1f}); "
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


def melodic_organization_lines(data, channels):
    if data is None:
        return []
    lines=["", "## Motivic material", "",
           "Recurring three- and four-note candidates; at least three independent occurrences. Recurrence does not establish thematic importance."]
    for row in data["motives"]:
        example=row["examples"][0]
        pitches="–".join(pitch_name(p) for p in example["pitches"])
        locations=", ".join(f"m. {x['start_measure']} ({instrument(channels,x['channel'])})" for x in row["examples"])
        flags=", ".join(f.replace("_", " ") for f in row["flags"]) or "recurrence"
        match=("proportional onset spacing" if "proportional" in row["representation"] else "exact relative pitch and rhythm")
        lines.append(f"- {row['length']}-note figure {pitches}; "
                     f"{row['independent']} independent occurrences; {match}; {flags}. Examples: {locations}.")
        durations=example["durations"]
        if durations and min(durations)>0:
            from math import gcd
            unit=gcd(*durations)
            lines.append("  Example note-duration proportions: " + ":".join(str(d//unit) for d in durations) + ".")
    if not data["motives"]:
        lines.append("No qualifying short motives recovered by this method; this does not establish their absence.")
    for heading, key in (("Extended melodic passages", "passages"),("Recurring figuration", "figurations")):
        lines.extend(["", "## "+heading, ""])
        if not data[key]:
            lines.append("No qualifying candidates recovered by this method.")
        for row in data[key]:
            contour={"arch":"arch-shaped", "valley":"valley-shaped"}.get(row["contour"],row["contour"])
            lines.append(f"- {instrument(channels,row['channel'])} (ch. {row['channel']+1}), "
                         f"attacks in {measure_label(row['start_measure'],row['end_attack_measure'])}: "
                         f"{row['qualification']}; {row['notes']} notes; "
                         f"{contour} contour, compass {pitch_name(row['pitch_min'])}–{pitch_name(row['pitch_max'])}; "
                         f"{melodic_motion(row['stepwise_share'], row['repeated_share'], row['leap_share'])}. "
                         f"Median sounding note duration: {musical_duration(row['median_note_quarters'])}.")
    lines.extend(["", "These are continuing monophonic fragments, not established phrases or principal melodies. Polyphonic and implied lines may be missed; repetitive or rhythmic material may remain among melodic candidates."])
    return lines


def accompaniment_lines(data, channels):
    if data is None:
        return []
    lines = ["", "## Accompaniment and figuration", "",
             "Pattern candidates from original MIDI attacks, including lowest/highest attack projections. These projections are not established independent voices or accompaniment roles."]
    names = {"broken triad": "Broken-triad figuration",
             "repeated chords": "Repeated chordal figuration",
             "sustained lower note": "Sustained bass-register figure",
             "alternating bass and chord": "Alternating bass and chords",
             "Alberti bass": "Alberti bass", "ostinato": "Ostinato"}
    views = {"all attacks": "all notes", "lowest attack": "lowest notes at each onset",
             "highest attack": "highest notes at each onset"}
    for row in data['examples']:
        loc = measure_label(row['start_measure'], row['end_measure'])
        prefix = f"- {names.get(row['kind'], row['kind'].capitalize())}: {instrument(channels,row['channel'])} (ch. {row['channel']+1}), {loc}; {views.get(row['view'], row['view'])}. "
        if row['kind'] == 'sustained lower note':
            lines.append(prefix + f"{pitch_name(row['pitch'])} sustained beneath at least two higher attacks in the same channel.")
        else:
            def cell_text(cell):
                return "–".join("/".join(pitch_name(p) for p in attack) for attack in cell)
            cells = "; ".join(cell_text(cell) for cell in row['example_cells'])
            lines.append(prefix + f"{row['cycles']} repetitions of the rhythmic or pitch pattern; musical examples: {cells}; {row['changed_cycles']} repetitions vary in pitch content.")
    if not data['examples']:
        lines.append("No qualifying patterns recovered by this method; this does not establish their absence.")
    lines.append("Candidate counts may overlap across projections and pattern types. Repeated chords may include dyads; sustained lower notes are not necessarily pedal points. Timing tolerance may merge nearby attacks. Musical function remains unverified.")
    return lines


def scale_characteristics_lines(data):
    if data is None:
        return []
    names = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
    def pitches(values):
        return ", ".join(names[p] for p in values) or "none"
    def labels(values):
        return "; ".join(f"{v['root']} {v['scale']}" for v in values) or "none"
    lines = ["", "## Scales and modal characteristics", "",
             "Duration-weighted pitch-collection compatibility, not modal-tonic determination. Membership is not confidence. Scale labels are possible interpretations of a collection.",
             f"Qualifying local windows: {data['qualified_window_count']}/{data['window_count']} (overlapping windows; not independent passages)."]
    for row, location in [(data['global_collection'], 'Global')] + [(w, measure_label(w['start_measure'], w['end_measure'])) for w in data['selected']]:
        if not row['candidates']:
            lines.append(f"- {location}: {row['status']} by this method.")
            continue
        ref = row['tonal_reference']
        context = f"{ref['tonic']} {ref['mode']}" if ref else "unavailable"
        lines.append(f"- {location}: leading major/minor tonal candidate {context} (context only).")
        for candidate in row['candidates']:
            lines.append(f"  - Collection {pitches(candidate['pitch_classes'])}; membership {candidate['membership']:.1%}, completeness {candidate['completeness']:.1%}; outside pitches {pitches(candidate['outside'])}; missing {pitches(candidate['missing'])}. Possible labels: {labels(candidate['possible_labels'])}. Labels sharing reference root: {labels(candidate['reference_root_labels'])}.")
    lines.append("Shared collections and symmetrical scales admit multiple interpretations. Chromatic departures, incomplete collections and changing harmony can produce coincidental fits; failure to qualify does not establish an absence of scale or mode. Minor-scale forms are not necessarily changes of key. Pitch spellings are conventional MIDI pitch-class labels, not score spelling.")
    return lines


def expressive_characteristics_lines(data, channels):
    if not data:
        return []
    out = []
    for row in data['tempo_trends']:
        term = 'Accelerando' if row['direction'] == 'rising' else 'Ritardando'
        out.append(f"- {measure_label(row['start_bar'],row['end_bar'])}: {term} candidate, "
                   f"{row['initial']:.1f} to {row['final']:.1f} quarter-note BPM.")
    for row in data['abrupt_passages']:
        detail = (f"; range {row['minimum']:.1f}–{row['maximum']:.1f}, returning near initial rate"
                  if row['returned_near_initial'] else
                  f"; range {row['minimum']:.1f}–{row['maximum']:.1f}")
        out.append(f"- {measure_label(row['start_bar'],row['end_bar'])}: sudden changes of tempo, "
                   f"{row['initial']:.1f} to {row['final']:.1f} quarter-note BPM{detail} "
                   f"({row['event_count']} abrupt changes).")
    for key in ('dynamic_trends','dynamic_contrasts'):
        for row in data[key]:
            term = ('Dynamic contrast' if key == 'dynamic_contrasts' else
                    'Crescendo-like dynamic development' if row['direction'] == 'rising' else 'Diminuendo-like dynamic development')
            out.append(f"- {measure_label(row['start'],row['end'])}, "
                       f"{instrument(channels,int(row['channel']))} (channel {int(row['channel'])+1}): "
                       f"{term} (average MIDI velocity {row['initial']:.1f} to {row['final']:.1f}).")
    if not out:
        return []
    return ["", "## Expressive characteristics", "",
            "Representative MIDI tempo and relative attack-velocity observations, not recovered score markings or acoustic loudness. Changes in texture can influence mean velocity.", "", *out]


def articulation_characteristics_lines(data, channels):
    if not data:
        return []
    coverage = data['coverage']
    out = ["", "## Articulation and ornamentation", "",
           f"Conservative monophonic coverage: {coverage['retained_notes']} of {coverage['source_notes']} notes ({100*data['coverage_fraction']:.1f}%). "
           "Overlapping notes are excluded; pedal-active intervals are excluded from duration-based classification. "
           "MIDI note lifetimes are not acoustic durations or recovered score markings.", ""]
    if data['extended_alternation_count']:
        out.append(f"Extended alternating figures: {data['extended_alternation_count']} candidates, not classified as localized ornaments here.")
    labels = {'detached':'Detached (staccato-like)', 'sustained':'Sustained (tenuto-like)', 'connected':'Connected (legato-like)',
              'upper_mordent_like':'Upper mordent-like figure', 'lower_mordent_like':'Lower mordent-like figure',
              'turn_like':'Turn-like figure', 'trill_like':'Trill-like figure', 'grace_note_like':'Grace-note-like figure'}
    category_order = (
        'detached',
        'sustained',
        'connected',
        'local_accent',
        'trill_like',
        'mordent_like',
        'turn_like',
        'grace_note_like',
    )
    for key in category_order:
        items = data['selected'].get(key, [])
        for row in items:
            ch = int(row['channel'])
            prefix = f"- {measure_label(*row['measures'])}, {instrument(channels,ch)} (channel {ch+1}): "
            kind = row['kind']
            if key in ('detached','sustained','connected'):
                detail = f"{labels[kind]} articulation across {row['interval_count']} successive note intervals (mean MIDI note length {100*row['mean_ratio']:.1f}% of onset spacing)."
            elif key == 'local_accent':
                detail = f"Local accent candidate: stronger note attack than surrounding notes (MIDI velocity {row['velocity']} versus {row['neighbor_median']:.1f})."
            else:
                detail = f"{labels[kind]}; notes {'–'.join(pitch_name(p) for p in row['pitches'])}, span {row['span_seconds']:.3f} s."
            out.append(prefix+detail)
    if not any(data['selected'].values()):
        out.append("No representative candidates qualified in the eligible material; this does not establish absence of articulation or ornaments.")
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

    meters = sorted({tuple(row["meter"]) for row in compact_measures})
    if tempo:
        terminology = musical_tempo(tempo["prevailing"], meters)
        if terminology:
            lines.append("Musical tempo: " + terminology + ".")

    if tempo:
        lines.append(
            f"MIDI tempo evidence: prevailing rate {tempo['prevailing']:.1f} "
            "quarter notes/minute "
            "(score-duration-weighted median); "
            f"observed range {tempo['minimum']:.1f}–"
            f"{tempo['maximum']:.1f}."
        )

    lines.append(
        "Meters: "
        + ", ".join(
            musical_meter(a,b) for a,b in meters
        )
        + "."
    )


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
                f"; compass "
                f"{pitch_name(channel['pitch_min'])}–"
                f"{pitch_name(channel['pitch_max'])}"
            )

            melody = channel.get("melodic") or {}

            count = melody.get("interval_count") or 0

            term = melodic_term(melody, channel["note_count"])
            text += "; " + term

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
    ])

    lines.extend(melodic_organization_lines(
        evidence.get("additional_theory", {}).get("melodic_organization"),
        channels,
    ))

    lines.extend(accompaniment_lines(
        evidence.get("additional_theory", {}).get("accompaniment"), channels,
    ))

    lines.extend(scale_characteristics_lines(
        evidence.get("additional_theory", {}).get("scale_characteristics")
    ))

    lines.extend(expressive_characteristics_lines(
        evidence.get("additional_theory", {}).get("expressive_characteristics"), channels
    ))

    lines.extend(articulation_characteristics_lines(
        evidence.get("additional_theory", {}).get("articulation_characteristics"), channels
    ))

    lines.extend(["", "## Chronological musical account", "",
                  "The following subdivisions are reporting windows, not established formal sections.", ""])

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

            repeated = sum(n for interval,n in intervals.items() if int(interval)==0)

            total = ascending+descending+repeated

            if total:

                lines.append(
                    "Extracted melodic lines: "
                    + melodic_direction(ascending, descending, repeated) + "."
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

            profile = item.get("consonance")
            if profile and profile["eligible_quarters"] > 0:
                lines.append(
                    "Conventional consonance/dissonance "
                    "(bass-preserving pitch reduction; duration of "
                    "sonorities with at least two pitch classes): "
                    f"{profile['consonant_share']:.0%} consonant, "
                    f"{profile['dissonant_share']:.0%} dissonant, "
                    f"{profile['unknown_share']:.0%} unclassified. "
                    "Interval-class relationships (may overlap): "
                    f"{profile['semitone_class_share']:.0%} semitone, "
                    f"{profile['whole_tone_class_share']:.0%} whole-tone, "
                    f"{profile['tritone_class_share']:.0%} tritone. "
                    "Longest continuous classified dissonant span "
                    f"within this window: {profile['longest_dissonant_quarters']:.1f} "
                    "quarter-note units. These are descriptive measures, "
                    "not contextual tension or resolution judgments."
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
                + rhythmic_contrast_description(item["features"])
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
    if 'musical-preparation' in records:
        e['musical_preparation'] = records['musical-preparation']
    return e
