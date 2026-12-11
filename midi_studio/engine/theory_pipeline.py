"""Direct MIDI-to-compact-theory evidence pipeline."""

from __future__ import annotations

import hashlib
import math

from bisect import bisect_right
from collections import Counter
from dataclasses import fields, is_dataclass
from enum import Enum
from fractions import Fraction
from pathlib import Path

import numpy as np

from midi_studio.midi.source import extract_midi

from midi_studio.score.analysis import analyze_source
from midi_studio.score.vertical import reconstruct_verticals
from midi_studio.score.continuity import analyze_continuity
from midi_studio.score.sequences import extract_sequences
from midi_studio.score.melodic_organization import melodic_organization
from midi_studio.score.accompaniment import accompaniment_patterns
from midi_studio.score.scale_characteristics import scale_characteristics
from midi_studio.score.expressive_characteristics import expressive_characteristics
from midi_studio.score.articulation_characteristics import articulation_characteristics

from midi_studio.score.repetition import (
    Representation,
    index_repetition,
)

from midi_studio.score.tonality import (
    analyze_global,
    analyze_windows,
)

from midi_studio.score.harmony import classify_verticals
from midi_studio.score.consonance import consonance_profiles

from midi_studio.score.harmonic_progressions import (
    build_timelines,
    analyze_progressions,
)

from midi_studio.score.metrical import analyze_meter

from midi_studio.score.rhythmic_assessment import (
    analyze_rhythmic_assessment,
)

from midi_studio.score.measure_features import (
    analyze_measure_features,
)

from midi_studio.score.structural_boundaries import (
    analyze_boundaries,
    boundary_inventory,
)

from midi_studio.engine.structural_reporting import (
    analyze_structural_recurrence,
)

from midi_studio.score.playability import run_playability

from midi_studio.score.instrument_profiles import (
    load_instrument_registry,
)

from midi_studio.engine.theory_report import (
    REPRESENTATION,
    PRESENTATION_VERSION,
    build_compact_theory,
    render_theory_report,
)

from midi_studio.engine.evidence_store import (
    EvidenceRecord,
    SourceIdentity,
    AnalysisIdentity,
)


PIPELINE_VERSION = "theory-pipeline-v10"
MUSICAL_PREPARATION_VERSION = "musical-preparation-v1:musical-briefing-v2"

PITCH_CLASSES = (
    "C","C#","D","Eb","E","F",
    "F#","G","Ab","A","Bb","B",
)


def normalize(value):

    if isinstance(value, Enum):
        return normalize(value.value)

    if isinstance(value, Fraction):
        return {
            "$fraction":[value.numerator,value.denominator]
        }

    if is_dataclass(value):
        return {
            f.name:normalize(getattr(value,f.name))
            for f in fields(value)
        }

    if isinstance(value,np.generic):
        return normalize(value.item())

    if isinstance(value,Path):
        return str(value)

    if isinstance(value,dict):

        result = {}

        for key,item in value.items():

            key = str(key)

            if key in result:
                raise ValueError("Serialized key collision")

            result[key] = normalize(item)

        return result

    if isinstance(value,(list,tuple)):
        return [normalize(x) for x in value]

    if isinstance(value,float):

        if not math.isfinite(value):
            raise ValueError("Nonfinite evidence")

        return value

    if value is None or isinstance(value,(str,int,bool)):
        return value

    raise TypeError(f"Unsupported value: {type(value)}")


def location_functions(mapping):

    starts = [m.start_tick for m in mapping.measures]

    def measure_at(tick):

        return max(
            1,
            min(len(starts),bisect_right(starts,tick)),
        )

    return measure_at


def chord_label(run):

    if run.root_pc is None:
        return "unclassified"

    root = PITCH_CLASSES[run.root_pc]

    suffix = {
        (0,4,7):" major",
        (0,3,7):" minor",
        (0,3,6):" diminished",
        (0,4,8):" augmented",
        (0,4,7,10):" dominant seventh",
        (0,4,7,11):" major seventh",
        (0,3,7,10):" minor seventh",
    }.get(tuple(run.structure))

    if suffix is not None:
        return root+suffix

    # Do not invent a chord quality for other collections.
    return (
        root+"-root collection ["
        + ", ".join(
            PITCH_CLASSES[x] for x in run.pitch_classes
        )
        + "]"
    )



# Recognizable, nonsymmetrical chord structures.
# Entries are ordered chord-member intervals above the root.
_INVERSION_STRUCTURES = {
    (0, 4, 7),
    (0, 3, 7),
    (0, 3, 6),
    (0, 4, 7, 10),
    (0, 4, 7, 11),
    (0, 3, 7, 10),
}


def qualify_inversion(root_pc, structure, bass_pc, inversion):
    """Qualify inversion only when chord and bass agree.

    The root remains a provisional harmonic interpretation.
    Symmetrical and unrecognized collections are excluded.
    """

    structure = tuple(structure)

    if structure not in _INVERSION_STRUCTURES:
        return None

    if root_pc is None or bass_pc is None:
        return None

    interval = (bass_pc - root_pc) % 12

    if interval not in structure:
        return None

    expected = structure.index(interval)

    if inversion != expected:
        return None

    return expected


def inversion_reporting_runs(harmony):
    """Consolidate adjacent observations for reporting only.

    Unlike progression runs, these retain the actual bass
    and qualified inversion. No recurrence policy is changed.
    """

    rows = []

    for observation in harmony.observations:
        v = observation.vertical
        h = observation.interpretation

        if h is None or h.root_pc is None:
            continue

        root = h.root_pc
        pcs = tuple(sorted(set(v.pitch_classes)))

        structure = tuple(
            sorted((pc - root) % 12 for pc in pcs)
        )

        bass = (
            v.bass_pitch % 12
            if v.bass_pitch is not None else None
        )

        inversion = None

        if bass == h.bass_pc:
            inversion = qualify_inversion(
                root, structure, bass, h.inversion
            )

        key = (root, structure, pcs, bass, inversion)

        if (
            rows
            and rows[-1]["end_tick"] == v.start_tick
            and rows[-1]["key"] == key
        ):
            rows[-1]["end_tick"] = v.end_tick
            continue

        rows.append({
            "start_tick": v.start_tick,
            "end_tick": v.end_tick,
            "key": key,
            "root_pc": root,
            "structure": structure,
            "pitch_classes": pcs,
            "bass_pc": bass,
            "inversion": inversion,
        })

    return rows


def compact_harmony(harmony,timelines,mapping, *, chord_cache=None):

    measure_at = location_functions(mapping)
    count = len(mapping.measures)

    width = (
        16 if count<=200
        else 32 if count<=500
        else 64
    )

    passages = []
    reporting_runs = inversion_reporting_runs(harmony)
    windows = [
        (mapping.measures[offset].start_tick,
         mapping.measures[min(count, offset+width)-1].end_tick)
        for offset in range(0, count, width)
    ]
    profiles = consonance_profiles(harmony, windows, mapping.ticks_per_beat, chord_cache=chord_cache)

    for offset in range(0,count,width):

        first = offset+1
        last = min(count,offset+width)

        a = mapping.measures[offset].start_tick
        b = mapping.measures[last-1].end_tick

        candidates = []

        duration = Fraction(0)

        for run in reporting_runs:

            overlap = (
                min(run["end_tick"], b)
                - max(run["start_tick"], a)
            )

            if overlap <= 0:
                continue

            duration += overlap
            candidates.append((overlap, run))

        # Select a few substantial chordal observations
        # from each reporting window, then order them
        # chronologically. This is not a complete progression.

        ranked = sorted(
            candidates,
            key=lambda item:(-item[0],item[1]["start_tick"]),
        )

        selected = []
        seen = set()

        for overlap,run in ranked:

            key = (
                run["root_pc"],
                run["structure"],
            )

            if key in seen:
                continue

            seen.add(key)

            # Reuse the established chord naming policy.
            from types import SimpleNamespace

            label = chord_label(SimpleNamespace(
                root_pc=run["root_pc"],
                structure=run["structure"],
                pitch_classes=run["pitch_classes"],
            ))

            selected.append({
                "measure": measure_at(
                    max(a, run["start_tick"])
                ),
                "start_tick": max(a, run["start_tick"]),
                "end_tick": min(b, run["end_tick"]),
                "root_pc": run["root_pc"],
                "structure": run["structure"],
                "bass_pc": run["bass_pc"],
                "inversion": run["inversion"],
                "label": label,
            })

            if len(selected)>=6:
                break

        selected.sort(
            key=lambda row:row["start_tick"]
        )

        passages.append({
            "start_measure":first,
            "end_measure":last,
            "classified_duration_share":
                float(duration/(b-a)),
            "representative_chords":selected,
            "consonance":profiles[offset//width],
        })

    return {
        "mode":harmony.mode,
        "library_version":harmony.library_version,
        "eligible_observations":
            harmony.eligible_observations,
        "classified_observations":
            harmony.classified_observations,
        "failed_observations":
            harmony.failed_observations,
        "passages":passages,
    }


def compact_progressions(timelines,mapping):

    scans = analyze_progressions(
        timelines,
        mapping,
        lengths=(4,),
        modes=("absolute",),
    )

    scan = scans["absolute",4]

    eligible = scan.select(
        minimum_quarters=2,
        require_root_diversity=True,
    )

    ordered = sorted(
        eligible,
        key=lambda group:(
            -group.duration_quarters,
            -len(group.occurrences),
        ),
    )

    examples = []
    seen = set()

    for group in ordered:

        first = group.occurrences[0]

        if first.bar_1 in seen:
            continue

        seen.add(first.bar_1)

        runs = timelines.interpreted[
            first.run_index:first.run_index+4
        ]

        bars = sorted({
            o.bar_1 for o in group.occurrences
        })

        examples.append({
            "chords":[chord_label(run) for run in runs],
            "signature":group.signature,
            "duration_quarters":group.duration_quarters,
            "occurrence_count":len(group.occurrences),
            "example_measures":bars[:8],
        })

        if len(examples)>=8:
            break

    return examples


def analyze_theory(path, *, include_briefing=False):

    path = Path(path)

    content = path.read_bytes()
    source_id = hashlib.sha256(content).hexdigest()

    source = extract_midi(path)
    doc = analyze_source(source)

    notes = source.notes
    mapping = source.measure_map

    if not mapping.measures:
        raise ValueError("No musical chronology available")

    measure_at = location_functions(mapping)

    verticals = reconstruct_verticals(notes,mapping)

    continuity = analyze_continuity(notes,verticals)

    sequences = extract_sequences(notes,continuity)

    melody = sequences.monophonic

    global_tonality = analyze_global(
        notes,verticals,mapping
    )

    windows = analyze_windows(
        notes,verticals,mapping,
        width=8,advance=4,
    )

    recurrence = index_repetition(
        sequences,
        Representation.RELATIVE_MELODIC_COMBINED,
        8,
    )

    count = len(mapping.measures)

    attacks = [Counter() for _ in range(count)]
    retained = [Counter() for _ in range(count)]
    transitions = [Counter() for _ in range(count)]

    for row in notes:

        channel = int(row["channel"])

        if channel != 9:

            attacks[int(row["bar"])][channel]+=1

    for sequence in melody.sequences:

        previous = None

        for event in sequence.events:

            index = measure_at(event.start_tick)-1

            retained[index][sequence.channel]+=1

            if previous is not None:

                transitions[index][
                    event.pitch-previous.pitch
                ]+=1

            previous = event

    chronology = []

    for i,measure in enumerate(mapping.measures):

        a = sum(attacks[i].values())
        b = sum(retained[i].values())

        if b>a:
            raise RuntimeError("Melodic accounting mismatch")

        chronology.append({
            "measure":i+1,
            "start_tick":measure.start_tick,
            "end_tick":measure.end_tick,
            "pitched_note_onsets":a,
            "retained_monophonic_onsets":b,
            "monophonic_onset_coverage":
                b/a if a else None,
            "source_channel_attacks":dict(attacks[i]),
            "monophonic_channel_attacks":dict(retained[i]),
            "signed_interval_counts":dict(transitions[i]),
        })

    if sum(
        sum(x.values()) for x in retained
    ) != melody.retained_note_count:

        raise RuntimeError("Melodic coverage mismatch")

    # Supply the same normalized interfaces used by
    # the successful compact reporting experiment.

    inputs = {
        "composition":{
            "midi_sha256":source_id,
            "ticks_per_beat":source.ticks_per_beat,
            "duration_seconds":source.duration_seconds,
            "measure_count":count,
            "total_notes":len(notes),
            "channels":doc.channels,
            "tempo_map":source.tempo_map,
            "time_signatures":source.time_signatures,
            "key_signatures":source.key_signatures,
            "extraction_errors":source.errors,
        },
        "measures":mapping.measures,
        "melodic-chronology":chronology,
        "global-tonality":global_tonality,
        "tonal-windows":windows,
        "monophonic-extraction":{
            "channels":melody.channels,
        },
        "source-notes":{
            "fields":notes.dtype.names,
            "rows":[
                [row[field] for field in notes.dtype.names]
                for row in notes
            ],
        },
        REPRESENTATION:{
            f.name:getattr(recurrence,f.name)
            for f in fields(recurrence)
            if f.name!="sequences"
        },
    }

    evidence = build_compact_theory(
        path.stem,
        lambda category:normalize(inputs[category]),
    )

    # Existing harmonic analysis.

    from midi_studio.score._chord_reuse import ChordReuse
    chord_cache = ChordReuse()
    harmony = classify_verticals(verticals, chord_cache=chord_cache)

    timelines = build_timelines(harmony)

    harmonic = compact_harmony(
        harmony,timelines,mapping, chord_cache=chord_cache
    )

    progressions = compact_progressions(
        timelines,mapping
    )

    # Existing metrical, rhythmic and structural equipment.

    grouped = analyze_meter(
        notes,mapping,
        verticals=verticals,
        perspectives=("grouped",),
    )["grouped"]

    rhythm = analyze_rhythmic_assessment(grouped)

    boundaries = []

    structural_recurrence = {
        "available": False,
        "reason": "unsupported grouped meter",
        "relationships": [],
    }

    unsupported = grouped["unsupported_measures"]

    if not unsupported:

        features = analyze_measure_features(
            mapping,
            grouped,
            continuity,
            melody,
            source.tempo_map,
            windows,
        )

        boundary_data = analyze_boundaries(
            features["rows"]
        )

        structural_recurrence = analyze_structural_recurrence(
            sequences,
            recurrence,
            features["rows"],
            boundary_data,
            source.ticks_per_beat,
        )

        inventory = boundary_inventory(boundary_data)

        for item in inventory:

            qualifying = [
                scale for scale in item["scales"]
                if scale["converging"]
            ]

            if not qualifying and not item["meter_transition"]:
                continue

            families = sorted({
                family
                for scale in qualifying
                for family in scale["families"]
            })

            if item["meter_transition"]:
                families.append("meter change")

            boundaries.append({
                "bar_1":item["bar_1"],
                "families":families,
                "scales":[s["scale"] for s in qualifying],
            })

    # Preserve tempo chronology in evidence, reporting
    # a modest sample of substantial tempo changes.

    tempo_changes = []
    previous = None

    for point in source.tempo_map:

        if (
            previous is None
            or abs(point.bpm-previous)>=5
        ):

            tempo_changes.append({
                "measure":measure_at(point.tick),
                "tick":point.tick,
                "bpm":point.bpm,
            })

            previous = point.bpm

    if len(tempo_changes)>16:

        indexes = sorted({
            round(i*(len(tempo_changes)-1)/15)
            for i in range(16)
        })

        tempo_examples = [
            tempo_changes[i] for i in indexes
        ]

    else:

        tempo_examples = tempo_changes

    registry = load_instrument_registry()

    if not registry.profiles:
        raise RuntimeError("Instrument profiles unavailable")

    diagnostics = run_playability(doc,registry)

    ranked = sorted(
        diagnostics,
        key=lambda item:(
            {"error":0,"warning":1,"info":2}.get(
                item.severity,9
            ),
            item.bar_start,
            item.channel,
        ),
    )

    evidence["additional_theory"] = normalize({
        "expressive_characteristics":expressive_characteristics(source),
        "articulation_characteristics": articulation_characteristics(source),
        "accompaniment":accompaniment_patterns(source, measure_at),
        "scale_characteristics":scale_characteristics(global_tonality, windows, count),
        "melodic_organization":melodic_organization(
            sequences, notes, source.ticks_per_beat
        ),
        "harmonic_metadata":{
            key:value for key,value in harmonic.items()
            if key!="passages"
        },
        "harmonic_passages":harmonic["passages"],
        "harmonic_recurrence":progressions,
        "rhythmic_passages":rhythm["passages"],
        "rhythmic_unsupported_measures":unsupported,
        "structural_boundaries":boundaries,
        "structural_recurrence":structural_recurrence,
        "tempo_changes":tempo_examples,
        "playability":{
            "count":len(diagnostics),
            "counts_by_rule":dict(Counter(
                item.rule_id for item in diagnostics
            )),
            "findings":diagnostics,
            "examples":ranked[:12],
        },
    })

    evidence["limitations"].extend([
        "Chordal observations are representative, not exhaustive.",
        "Structural boundaries are evidence-based candidates.",
        "Instrument profiles provide advisory playability checks.",
        "Tempo indications are quarter-note rates.",
    ])

    if unsupported:

        evidence["limitations"].append(
            "Structural feature integration omitted because "
            "some grouped meters are unsupported."
        )

    if include_briefing:
        from midi_studio.engine.musical_briefing import prepare_musical_briefing
        evidence["musical_preparation"] = prepare_musical_briefing(
            evidence, notes, mapping, global_tonality, windows
        )

    if hashlib.sha256(
        path.read_bytes()
    ).hexdigest()!=source_id:

        raise RuntimeError(
            "MIDI source changed during analysis"
        )

    return evidence


def production_records(evidence):

    """Organize compact evidence for ordinary application use."""

    yield EvidenceRecord(
        "overview","composition",
        {
            key:evidence[key]
            for key in (
                "format",
                "source",
                "chronology",
                "global_tonality",
                "melodic_coverage",
                "limitations",
                "extraction_errors",
            )
        },
    )

    for channel,row in sorted(
        evidence["channels"].items(),
        key=lambda item:int(item[0]),
    ):

        yield EvidenceRecord(
            f"channel:{channel}",
            "instrument",
            row,
            channel=int(channel),
        )

    for row in evidence["measure_evidence"]:

        measure = row["measure"]

        yield EvidenceRecord(
            f"measure:{measure}",
            "measure",
            row,
            measure,measure,
        )

    for index,row in enumerate(
        evidence["tonal_windows"]
    ):

        yield EvidenceRecord(
            f"tonality:{index}",
            "tonality",
            row,
            row["start_measure"],
            row["end_measure"],
        )

    recurrence = evidence["recurrence"]

    yield EvidenceRecord(
        "recurrence-summary",
        "recurrence-summary",
        {
            key:value for key,value in recurrence.items()
            if key!="selected_patterns"
        },
    )

    for pattern in recurrence["selected_patterns"]:

        yield EvidenceRecord(
            pattern["pattern_id"],
            "recurring-figure",
            pattern,
        )

        for index,example in enumerate(pattern["examples"]):

            measure = example["measure"]

            yield EvidenceRecord(
                f"{pattern['pattern_id']}:{index}",
                "recurring-figure-example",
                {
                    "pattern_id":pattern["pattern_id"],
                    **example,
                },
                measure,measure,
                example["native"]["channel"],
            )

    extra = evidence["additional_theory"]

    for index,row in enumerate(
        extra["harmonic_passages"]
    ):

        yield EvidenceRecord(
            f"harmony:{index}",
            "harmony",
            row,
            row["start_measure"],
            row["end_measure"],
        )

    for index,row in enumerate(
        extra["rhythmic_passages"]
    ):

        yield EvidenceRecord(
            f"rhythm:{index}",
            "rhythmic-contrast",
            row,
            row["start"],row["end"],
        )

    for index,row in enumerate(
        extra["structural_boundaries"]
    ):

        yield EvidenceRecord(
            f"boundary:{index}",
            "structural-boundary",
            row,
            row["bar_1"],row["bar_1"],
        )

    structural = extra.get("structural_recurrence")

    if structural is not None:

        yield EvidenceRecord(
            "structural-recurrence-summary",
            "structural-recurrence-summary",
            {
                key:value for key,value in structural.items()
                if key!="relationships"
            },
        )

        for row in structural["relationships"]:

            # Index both passages independently so retrieval
            # by measure does not falsely include their gap.

            for side in ("source", "target"):

                yield EvidenceRecord(
                    f"{row['relationship_id']}:{side}",
                    "structural-recurrence",
                    {**row, "indexed_side":side},
                    row[f"{side}_start_measure"],
                    row[f"{side}_end_measure"],
                )

    for index,row in enumerate(
        extra["playability"]["findings"]
    ):

        yield EvidenceRecord(
            f"playability:{index}",
            "playability",
            row,
            row["bar_start"],row["bar_end"],
            row["channel"] if row["channel"]>=0 else None,
        )

    yield EvidenceRecord(
        "additional-summary",
        "additional-theory",
        {
            key:value
            for key,value in extra.items()
            if key not in (
                "harmonic_passages",
                "rhythmic_passages",
                "structural_boundaries",
                "structural_recurrence",
                "playability",
            )
        },
    )

    if "musical_preparation" in evidence:
        yield EvidenceRecord(
            "musical-preparation", "musical-preparation",
            evidence["musical_preparation"],
        )

    yield EvidenceRecord(
        "theory-report","report",
        {"text":render_theory_report(evidence),
         "presentation_version": PRESENTATION_VERSION},
    )


def valid_musical_preparation(preparation, source_id):
    """Check the persisted reporting contract and specimen identity."""
    if not isinstance(source_id, str) or len(source_id) != 64:
        return False
    if not isinstance(preparation, dict):
        return False
    briefing = preparation.get("briefing")
    retained = preparation.get("evidence")
    summary = preparation.get("summary")
    if not isinstance(briefing, dict) or briefing.get("format") != "musical-briefing-v2":
        return False
    source = briefing.get("source")
    if not isinstance(source, dict) or source.get("midi_sha256") != source_id:
        return False
    return (isinstance(retained, dict)
            and all(isinstance(retained.get(k), dict) for k in ("motivic", "harmonic", "observations"))
            and isinstance(summary, str) and bool(summary.strip()))


def publish_theory(store,path, *, force=False, include_briefing=False):

    path = Path(path)

    content = path.read_bytes()

    source = SourceIdentity(
        hashlib.sha256(content).hexdigest(),
        len(content),
    )

    # Include the actual default instrument profile
    # contents and harmonic library version in identity.

    import music21

    from midi_studio.score.instrument_profiles import (
        _BUNDLED_PROFILES_PATH,
    )

    identity = AnalysisIdentity.create(
        source.source_id,
        "theory",
        PIPELINE_VERSION,
        configuration={
            "music21":music21.__version__,
            "instrument_profiles_sha256":
                hashlib.sha256(
                    _BUNDLED_PROFILES_PATH.read_bytes()
                ).hexdigest(),
            "recurrence_length":8,
            "pattern_limit":12,
            "occurrence_limit":8,
            "tonal_window_width":8,
            "tonal_window_advance":4,
            **({"musical_preparation": MUSICAL_PREPARATION_VERSION}
               if include_briefing else {}),
        },
    )

    aid = identity.analysis_id

    # Reuse before expensive analytical work.

    if not force and store.analysis(aid) is not None:

        if include_briefing:
            # Identity alone does not establish that a cached preparation
            # is complete. Do not silently replace an incompatible snapshot.
            record = store.record(aid, "musical-preparation",
                                  max_payload_bytes=8 * 1024 * 1024)
            if record is None or not valid_musical_preparation(
                record.payload, source.source_id
            ):
                raise ValueError(
                    "Cached musical preparation is incompatible; "
                    "explicit reanalysis is required."
                )
        return aid,True

    evidence = analyze_theory(path, **({"include_briefing": True}
                                      if include_briefing else {}))
    if include_briefing and not valid_musical_preparation(
        evidence.get("musical_preparation"), source.source_id
    ):
        raise ValueError("Compatible musical preparation unavailable")

    if evidence["source"]["midi_sha256"]!=source.source_id:

        raise RuntimeError(
            "Source identity changed before publication"
        )

    store.publish(
        source,
        identity,
        production_records(evidence),
        **({"replace": True} if force else {}),
    )

    return aid,False
