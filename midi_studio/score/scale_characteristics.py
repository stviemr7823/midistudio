"""Bounded pitch-collection compatibility; does not infer modal tonics."""
from collections import defaultdict


PROFILES = {
    "major": (0, 2, 4, 5, 7, 9, 11),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "phrygian": (0, 1, 3, 5, 7, 8, 10),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "natural minor": (0, 2, 3, 5, 7, 8, 10),
    "locrian": (0, 1, 3, 5, 6, 8, 10),
    "harmonic minor": (0, 2, 3, 5, 7, 8, 11),
    "melodic minor ascending": (0, 2, 3, 5, 7, 9, 11),
    "major pentatonic": (0, 2, 4, 7, 9),
    "minor pentatonic": (0, 3, 5, 7, 10),
    "major blues": (0, 2, 3, 4, 7, 9),
    "minor blues": (0, 3, 5, 6, 7, 10),
    "whole tone": (0, 2, 4, 6, 8, 10),
    "octatonic half-whole": (0, 1, 3, 4, 6, 7, 9, 10),
    "octatonic whole-half": (0, 2, 3, 5, 6, 8, 9, 11),
}

NAMES = [
    "C", "C#", "D", "Eb", "E", "F",
    "F#", "G", "Ab", "A", "Bb", "B",
]

def collection(root, profile):
    return frozenset(
        (root + degree) % 12
        for degree in profile
    )

# Consolidate identical pitch-class sets before recognition.
# Shared collections retain all possible root/mode labels.
COLLECTIONS = defaultdict(list)

for name, profile in PROFILES.items():
    for root in range(12):
        pcs = collection(root, profile)
        COLLECTIONS[pcs].append((root, name))

def recognize(weights, tonic=None):
    weights = {
        int(pc): float(weight)
        for pc, weight in weights.items()
        if weight > 0
    }

    observed = set(weights)
    total = sum(weights.values())

    result = {
        "observed": sorted(observed),
        "tonic_supplied": tonic,
        "chromatic_saturation": len(observed) == 12,
        "candidates": [],
    }

    if len(observed) < 5 or total <= 0:
        result["status"] = "insufficient evidence"
        return result

    candidates = []

    for pcs, labels in COLLECTIONS.items():
        membership = sum(
            weight for pc, weight in weights.items()
            if pc in pcs
        ) / total

        completeness = len(observed & pcs) / len(pcs)

        if membership < 0.90:
            continue

        if completeness < 0.80:
            continue

        candidates.append({
            "pitch_classes": sorted(pcs),
            "membership": membership,
            "completeness": completeness,
            "outside": sorted(observed - pcs),
            "missing": sorted(pcs - observed),
            "possible_labels": [
                {"root": NAMES[root], "scale": name}
                for root, name in labels
            ],
            "tonic_compatible_labels": [
                {"root": NAMES[root], "scale": name}
                for root, name in labels
                if tonic is not None and root == tonic
            ],
        })

    # Prefer complete exact collections, then close fits.
    # Do not treat this ordering as a confidence estimate.
    candidates.sort(
        key=lambda row: (
            -row["membership"],
            -row["completeness"],
            len(row["pitch_classes"]),
            row["pitch_classes"],
        )
    )

    result["candidates"] = candidates[:3]

    result["status"] = (
        "collection candidates"
        if candidates
        else "no qualifying collection"
    )

    return result


def describe(inter, first, last):
    weights = inter.evidence.weights
    result = recognize(dict(enumerate(weights)))
    leading = inter.leading
    result.update(start_measure=first, end_measure=last,
                  weights=[str(w) for w in weights],
                  weighting=str(inter.evidence.weighting),
                  tonal_reference=None if leading is None else {
                      "tonic": leading.tonic, "tonic_pc": leading.tonic_pc,
                      "mode": leading.mode, "correlation": leading.correlation,
                      "margin": inter.margin})
    for candidate in result["candidates"]:
        candidate["reference_root_labels"] = [label for label in candidate["possible_labels"]
            if leading is not None and label["root"] == NAMES[leading.tonic_pc]]
        assert not candidate["tonic_compatible_labels"]
    return result

def scale_characteristics(global_tonal, windows, measure_count):
    overall = describe(global_tonal, 1, measure_count)
    local = [describe(w.interpretation, w.start_bar_1, w.end_bar_1) for w in windows]
    qualified = [r for r in local if r["candidates"]]
    ranked = sorted(qualified, key=lambda r: (-r["candidates"][0]["membership"], -r["candidates"][0]["completeness"], r["start_measure"]))
    selected, seen = [], set()
    for diverse in (True, False):
        for row in ranked:
            if len(selected) >= 6: break
            identity = tuple(row["candidates"][0]["pitch_classes"])
            if diverse and identity in seen: continue
            if any(row["start_measure"] <= x["end_measure"] and x["start_measure"] <= row["end_measure"] for x in selected): continue
            selected.append(row); seen.add(identity)
    selected.sort(key=lambda r: r["start_measure"])
    return {"global_collection": overall, "selected": selected,
            "window_count": len(local), "qualified_window_count": len(qualified)}
