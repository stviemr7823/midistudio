"""Instrument profile registry and SoundFont-first channel resolver."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QStandardPaths

from midi_studio.models import ChannelSummary

_BUNDLED_PROFILES_PATH = Path(__file__).resolve().parent.parent / "data" / "instruments.json"


@dataclass(slots=True)
class InstrumentProfile:
    profile_id: str
    label: str
    gm_programs: list[int] = field(default_factory=list)
    name_aliases: list[str] = field(default_factory=list)
    range_hard: tuple[int, int] = (0, 127)
    range_comfort: tuple[int, int] = (0, 127)
    polyphony_mode: str = "ensemble"  # "monophonic" | "bowed_string" | "keyboard" | "ensemble"
    open_strings: list[int] = field(default_factory=list)
    max_hand_span: Optional[int] = None
    max_breath_sec: Optional[float] = None
    min_rest_sec: Optional[float] = None


def _normalize_name(text: str) -> str:
    cleaned = re.sub(r"[_\-/]+", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _alias_matches(normalized_name: str, normalized_alias: str) -> bool:
    if not normalized_alias:
        return False
    # Short abbreviations (<= 3 chars, e.g. "cl", "ob", "hn", "vln") require whole-word match
    if len(normalized_alias) <= 3:
        return re.search(rf"\b{re.escape(normalized_alias)}\b", normalized_name) is not None
    return normalized_alias in normalized_name


def user_profiles_path() -> Path:
    raw = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
    base = Path(raw) if raw else Path.home() / ".config" / "midi_studio"
    return base / "instruments_user.json"


class InstrumentRegistry:
    """Holds merged built-in and user instrument profiles with fast alias/program lookup."""

    def __init__(self, profiles: dict[str, InstrumentProfile]) -> None:
        self.profiles = profiles
        self._program_map: dict[int, InstrumentProfile] = {}
        self._alias_index: list[tuple[str, InstrumentProfile]] = []

        for prof in profiles.values():
            for prog in prof.gm_programs:
                self._program_map[int(prog)] = prof
            for alias in prof.name_aliases:
                norm = _normalize_name(alias)
                if norm:
                    self._alias_index.append((norm, prof))

        # Longest alias wins so "english horn" beats "horn" and "bassoon" beats "bass"
        self._alias_index.sort(key=lambda item: len(item[0]), reverse=True)

    def get(self, profile_id: str) -> Optional[InstrumentProfile]:
        return self.profiles.get(profile_id)

    def match_name(self, preset_name: str) -> Optional[InstrumentProfile]:
        norm = _normalize_name(preset_name)
        if not norm:
            return None
        for alias, prof in self._alias_index:
            if _alias_matches(norm, alias):
                return prof
        return None

    def resolve_channel(
        self,
        summary: ChannelSummary,
        manual_override_id: Optional[str] = None,
    ) -> Optional[InstrumentProfile]:
        if manual_override_id:
            return self.profiles.get(manual_override_id)

        if summary.is_percussion:
            return None

        # 1. SoundFont/DLS preset name takes precedence for non-GM and GM banks alike
        if summary.sf_name:
            return self.match_name(summary.sf_name)

        # 2. Fallback to GM program only when no SoundFont preset name resolved
        return self._program_map.get(summary.program)


def load_instrument_registry(
    bundled_path: Path = _BUNDLED_PROFILES_PATH,
    user_path: Optional[Path] = None,
) -> InstrumentRegistry:
    raw_data: dict[str, dict] = {}
    if bundled_path.is_file():
        raw_data.update(json.loads(bundled_path.read_text(encoding="utf-8")))

    override_file = user_path or user_profiles_path()
    if override_file.is_file():
        user_data = json.loads(override_file.read_text(encoding="utf-8"))
        for pid, spec in user_data.items():
            if pid in raw_data and isinstance(spec, dict):
                raw_data[pid] = {**raw_data[pid], **spec}
            else:
                raw_data[pid] = spec

    profiles: dict[str, InstrumentProfile] = {}
    for pid, spec in raw_data.items():
        hard = spec.get("range_hard", [0, 127])
        comfort = spec.get("range_comfort", hard)
        profiles[pid] = InstrumentProfile(
            profile_id=pid,
            label=spec.get("label", pid.replace("_", " ").title()),
            gm_programs=[int(p) for p in spec.get("gm_programs", [])],
            name_aliases=[str(a) for a in spec.get("name_aliases", [])],
            range_hard=(int(hard[0]), int(hard[1])),
            range_comfort=(int(comfort[0]), int(comfort[1])),
            polyphony_mode=str(spec.get("polyphony_mode", "ensemble")),
            open_strings=[int(n) for n in spec.get("open_strings", [])],
            max_hand_span=int(spec["max_hand_span"]) if spec.get("max_hand_span") is not None else None,
            max_breath_sec=float(spec["max_breath_sec"]) if spec.get("max_breath_sec") is not None else None,
            min_rest_sec=float(spec["min_rest_sec"]) if spec.get("min_rest_sec") is not None else None,
        )

    return InstrumentRegistry(profiles)