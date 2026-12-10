"""Bounded provider-facing melodic evidence; no analysis or writes."""
import json
from .melodic_summary import summarize_melodic
from .melodic_report import _names

MAX_BYTES = 1800

def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")

def project_melodic(summary):
    s = summary
    names = _names(s)
    def part(p):
        return names.get(p, p)[:64]
    result = {"method": "qualified melodic detector", "notes": s["note_count"],
              "supported": s["supported_notes"], "possible": s["possible_notes"],
              "percussion_excluded": s["note_labels"].get("excluded_percussion", 0),
              "examples": []}
    def add(row):
        result["examples"].append(row)
        if len(encoded({"melodic_evidence": result})) > MAX_BYTES:
            result["examples"].pop()
    # Interleave distinct musical categories before adding extra motives.
    def motive(m):
        row = {"motive": m["motive_id"], "intervals_semitones": m["intervals_semitones"],
               "onset_ratio": m["onset_gap_ratio"], "ensemble": m["ensemble_occurrences"],
               "instrumental": m["instrumental_occurrences"]}
        o = next((o for o in s["occurrences"] if o["motive_id"] == m["motive_id"]), None)
        if o:
            row["example"] = {"measure": o["midi_measure_start"], "parts": [part(p) for p in o["parts"][:4]],
                              "parts_total": len(o["parts"]), "occurrence_label": o["label"]}
        return row
    for m in s["motives"][:2]:
        add(motive(m))
    for p in s["passages"][:1]:
        if p["note_count"] >= 5:
            add({"passage": p["passage_id"], "part": part(p["part"]), "measures": [p["midi_measure_start"], p["midi_measure_end"]],
                 "notes": p["note_count"], "supported_fragments": p["supported_fragments"]})
    for p in sorted(s["part_presence"], key=lambda p: -p["melodic_candidate"])[:2]:
        add({"part": part(p["part"]), "candidate_fragments": p["melodic_candidate"], "figuration_fragments": p["figuration_candidate"]})
    for c in s["conflict_examples"][:1]:
        add({"conflict": c["note_id"], "part": part(c["part"]), "measure": c["midi_measure_start"],
             "bass": c["bass_evidence"], "figuration": c["figuration_evidence"]})
    for m in s["motives"][2:4]:
        add(motive(m))
    return result

def augment_preparation(preparation, evidence, snapshot):
    """Copy the provider projection only. Preserve old review on any unavailable evidence."""
    try:
        if snapshot is None or snapshot.source_id != evidence.get("source", {}).get("midi_sha256"):
            return preparation
        summary = summarize_melodic(snapshot)
        if summary is None or summary["source_id"] != snapshot.source_id:
            return preparation
        briefing = dict(preparation["briefing"])
        briefing["melodic_evidence"] = project_melodic(summary)
        return dict(preparation, briefing=briefing)
    except Exception:
        return preparation
