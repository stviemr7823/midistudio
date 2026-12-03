"""Unified SF2 / DLS preset inspector and multi-bank SoundFontStack builder."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Iterable

from midi_studio.audio.models import PresetEntry, SoundFontStack


def inspect_sf2(path: Path) -> list[PresetEntry]:
    """Read preset headers (phdr) from an SF2/SF3 file using stdlib RIFF parsing."""
    data = path.read_bytes()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"sfbk":
        raise ValueError(f"Not a valid SF2/SF3 file: {path}")

    pos = 12
    while pos < len(data) - 8:
        chunk_id = data[pos : pos + 4]
        chunk_size = struct.unpack_from("<I", data, pos + 4)[0]

        if chunk_id == b"LIST" and data[pos + 8 : pos + 12] == b"pdta":
            return _parse_sf2_pdta(data, pos + 12, pos + 8 + chunk_size, path)

        pos += 8 + chunk_size + (chunk_size % 2)

    return []


def _parse_sf2_pdta(data: bytes, start: int, end: int, path: Path) -> list[PresetEntry]:
    presets: list[PresetEntry] = []
    pos = start
    while pos < end - 8:
        chunk_id = data[pos : pos + 4]
        chunk_size = struct.unpack_from("<I", data, pos + 4)[0]
        chunk_data = data[pos + 8 : pos + 8 + chunk_size]

        if chunk_id == b"phdr":
            # 38 bytes per preset header; last entry is the "EOP" sentinel.
            for i in range(0, len(chunk_data) - 38, 38):
                name = chunk_data[i : i + 20].split(b"\x00")[0].decode("latin-1", errors="replace").strip()
                program, bank = struct.unpack_from("<HH", chunk_data, i + 20)
                if name != "EOP":
                    presets.append(PresetEntry(bank=bank, program=program, name=name, source_path=path))
            break

        pos += 8 + chunk_size + (chunk_size % 2)

    return presets


def inspect_dls(path: Path) -> list[PresetEntry]:
    """Read instrument headers from a DLS file using stdlib RIFF parsing."""
    data = path.read_bytes()
    if len(data) < 12 or data[:4] != b"RIFF":
        raise ValueError(f"Not a valid RIFF file: {path}")

    if data[8:12] not in (b"DLS ", b"dls "):
        raise ValueError(f"Not a DLS file: {path}")

    pos = 12
    while pos < len(data) - 8:
        chunk_id = data[pos : pos + 4]
        chunk_size = struct.unpack_from("<I", data, pos + 4)[0]

        if chunk_id == b"LIST" and data[pos + 8 : pos + 12] == b"lins":
            return _parse_dls_lins(data, pos + 12, pos + 8 + chunk_size, path)

        pos += 8 + chunk_size + (chunk_size % 2)

    return []


def _parse_dls_lins(data: bytes, start: int, end: int, path: Path) -> list[PresetEntry]:
    presets: list[PresetEntry] = []
    pos = start
    while pos < end - 8:
        chunk_id = data[pos : pos + 4]
        chunk_size = struct.unpack_from("<I", data, pos + 4)[0]

        if chunk_id == b"LIST" and data[pos + 8 : pos + 12] == b"ins ":
            entry = _parse_dls_instrument(data, pos + 12, pos + 8 + chunk_size, path)
            if entry is not None:
                presets.append(entry)

        pos += 8 + chunk_size + (chunk_size % 2)

    return presets


def _parse_dls_instrument(data: bytes, start: int, end: int, path: Path) -> PresetEntry | None:
    name = ""
    bank = 0
    program = 0
    has_header = False
    pos = start

    while pos < end - 8:
        chunk_id = data[pos : pos + 4]
        chunk_size = struct.unpack_from("<I", data, pos + 4)[0]
        chunk_data = data[pos + 8 : pos + 8 + chunk_size]

        if chunk_id == b"insh" and len(chunk_data) >= 12:
            _regions, raw_bank, raw_prog = struct.unpack_from("<III", chunk_data)
            is_drum = bool(raw_bank & 0x80000000)
            bank = 128 if is_drum else ((raw_bank >> 8) & 0x7F)
            program = raw_prog & 0x7F
            has_header = True
        elif chunk_id == b"LIST" and data[pos + 8 : pos + 12] == b"INFO":
            name = _parse_dls_info_name(data, pos + 12, pos + 8 + chunk_size)

        pos += 8 + chunk_size + (chunk_size % 2)

    if not has_header and not name:
        return None
    return PresetEntry(bank=bank, program=program, name=name or f"Program {program}", source_path=path)


def _parse_dls_info_name(data: bytes, start: int, end: int) -> str:
    pos = start
    while pos < end - 8:
        chunk_id = data[pos : pos + 4]
        chunk_size = struct.unpack_from("<I", data, pos + 4)[0]
        if chunk_id == b"INAM":
            raw = data[pos + 8 : pos + 8 + chunk_size]
            return raw.split(b"\x00")[0].decode("latin-1", errors="replace").strip()
        pos += 8 + chunk_size + (chunk_size % 2)
    return ""


def inspect_bank(path: str | Path) -> list[PresetEntry]:
    """Auto-detect SF2/SF3 or DLS and return its preset entries."""
    p = Path(path)
    if not p.is_file():
        return []
    suffix = p.suffix.lower()
    if suffix in (".sf2", ".sf3"):
        return inspect_sf2(p)
    if suffix == ".dls":
        return inspect_dls(p)
    try:
        return inspect_sf2(p)
    except ValueError:
        return inspect_dls(p)


def load_soundfont_stack(paths: Iterable[str | Path]) -> SoundFontStack:
    """Load multiple SoundFonts in FluidSynth override order (later overrides earlier)."""
    stack = SoundFontStack()
    for raw in paths:
        p = Path(raw)
        if not p.is_file():
            continue
        stack.paths.append(p)
        try:
            for entry in inspect_bank(p):
                stack.presets[(entry.bank, entry.program)] = entry
        except Exception:
            continue
    return stack