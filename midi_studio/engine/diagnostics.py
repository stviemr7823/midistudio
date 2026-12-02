"""Shared Diagnostic contract and coalescing helpers for symbolic and acoustic checks."""

from __future__ import annotations

from dataclasses import dataclass

_SEVERITY_RANK: dict[str, int] = {
    "error": 0,
    "warning": 1,
    "info": 2,
}


@dataclass(slots=True)
class Diagnostic:
    rule_id: str
    tier: str       # "symbolic" | "acoustic"
    severity: str   # "error" | "warning" | "info"
    channel: int    # 0-15, or -1 for global/mix-level findings
    bar_start: int  # 1-based bar number
    bar_end: int    # 1-based bar number
    time_sec: float
    summary: str


def coalesce_diagnostics(items: list[Diagnostic]) -> list[Diagnostic]:
    """Merge contiguous diagnostics sharing (rule_id, channel) within 1 bar."""
    if not items:
        return []

    ordered = sorted(
        items,
        key=lambda d: (
            d.channel,
            d.rule_id,
            d.bar_start,
            d.bar_end,
            d.time_sec,
            _SEVERITY_RANK.get(d.severity, 9),
        ),
    )

    merged: list[Diagnostic] = []
    merge_counts: dict[int, int] = {}

    for item in ordered:
        if not merged:
            cloned = _clone_diagnostic(item)
            merged.append(cloned)
            merge_counts[id(cloned)] = 1
            continue

        prev = merged[-1]
        same_bucket = (
            prev.rule_id == item.rule_id
            and prev.tier == item.tier
            and prev.channel == item.channel
        )
        # Contiguous or within a 1-bar gap (1-based bar numbers)
        adjacent = item.bar_start <= prev.bar_end + 2

        if same_bucket and adjacent:
            prev.bar_end = max(prev.bar_end, item.bar_end)
            if item.time_sec < prev.time_sec:
                prev.time_sec = item.time_sec
            if _SEVERITY_RANK.get(item.severity, 9) < _SEVERITY_RANK.get(prev.severity, 9):
                prev.severity = item.severity
            count = merge_counts.get(id(prev), 1) + 1
            merge_counts[id(prev)] = count
            base_summary = prev.summary.split(" [+", 1)[0]
            prev.summary = f"{base_summary} [+{count - 1} more in span]"
        else:
            cloned = _clone_diagnostic(item)
            merged.append(cloned)
            merge_counts[id(cloned)] = 1

    merged.sort(
        key=lambda d: (
            d.bar_start,
            d.time_sec,
            _SEVERITY_RANK.get(d.severity, 9),
            d.channel,
            d.rule_id,
        )
    )
    return merged

def _clone_diagnostic(item: Diagnostic) -> Diagnostic:
    return Diagnostic(
        rule_id=item.rule_id,
        tier=item.tier,
        severity=item.severity,
        channel=item.channel,
        bar_start=item.bar_start,
        bar_end=item.bar_end,
        time_sec=item.time_sec,
        summary=item.summary,
    )