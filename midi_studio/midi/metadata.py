"""Conservative descriptive metadata for synchronous Standard MIDI files."""
from dataclasses import dataclass
from typing import Mapping
import re

import mido

from .working_copy import WorkingMidi


@dataclass(frozen=True)
class MidiMetadata:
    title: str = ""
    composer: str = ""
    arranger: str = ""
    copyright: str = ""
    date: str = ""
    comments: str = ""
    additional_text: tuple[str, ...] = ()


_LABELS = {"composer": "Composer", "arranger": "Arranger",
           "date": "Date", "comments": "Comments"}
_EDITABLE = {"title", "copyright", *_LABELS}
_PATTERN = re.compile(r"^(Composer|Arranger|Date|Comments?):[ \t]?(.*)$",
                      re.IGNORECASE | re.DOTALL)


def _field(message, track_index, *, first_name=True):
    if message.type == "track_name" and track_index == 0 and first_name:
        return "title", message.name
    if message.type == "copyright":
        return "copyright", message.text
    if message.type == "text":
        match = _PATTERN.fullmatch(message.text)
        if match:
            key = match[1].lower()
            return ("comments" if key == "comment" else key), match[2]
    return None


def read_metadata(midi: mido.MidiFile) -> MidiMetadata:
    """First nonempty recognized value wins; retain other text for inspection.

    Track zero's name is a sequence-title convention, not proof of title.
    Type 2 sequences have no single title and are not editable here.
    """
    values = {}
    extra = []
    for index, track in enumerate(midi.tracks):
        first_name = True
        for message in track:
            item = _field(message, index, first_name=first_name)
            if message.type == "track_name":
                first_name = False
            if item and not (midi.type == 2 and item[0] == "title"):
                key, value = item
                if value and not values.get(key):
                    values[key] = value
                elif value:
                    extra.append(f"{key}: {value}")
            elif message.type == "text":
                extra.append(message.text)
    return MidiMetadata(**values, additional_text=tuple(extra))


def _changes(midi, changes):
    if midi.type not in (0, 1) or not midi.tracks:
        raise ValueError("Metadata editing requires a synchronous MIDI file with a track")
    current = read_metadata(midi)
    result = {}
    for key, value in changes.items():
        if key not in _EDITABLE or not isinstance(value, str):
            raise ValueError(f"Invalid metadata field: {key}")
        try:
            value.encode(midi.charset)
        except UnicodeEncodeError as exc:
            raise ValueError(f"{key} cannot be encoded using {midi.charset}") from exc
        if value != getattr(current, key):
            if key == "title" and sum(msg.type == "track_name" for msg in midi.tracks[0]) > 1:
                raise ValueError("Multiple first-track names make title editing ambiguous")
            result[key] = value
    return result


def _message(key, value, time=0):
    if key == "title":
        return mido.MetaMessage("track_name", name=value, time=time)
    if key == "copyright":
        return mido.MetaMessage("copyright", text=value, time=time)
    return mido.MetaMessage("text", text=f"{_LABELS[key]}: {value}", time=time)


def update_metadata(midi: mido.MidiFile, changes: Mapping[str, str]) -> None:
    """Replace only explicitly changed fields; retain unrelated absolute ticks.

    Existing recognized occurrences of a changed field are consolidated into
    one event at the first occurrence's position. New fields enter track zero.
    """
    changed = _changes(midi, changes)
    if not changed:
        return
    seen = set()
    for index, track in enumerate(midi.tracks):
        retained = []
        pending = 0
        first_name = True
        for message in track:
            pending += message.time
            item = _field(message, index, first_name=first_name)
            if message.type == "track_name":
                first_name = False
            if item and item[0] in changed:
                key = item[0]
                if key not in seen and changed[key]:
                    retained.append(_message(key, changed[key], pending))
                    pending = 0
                seen.add(key)
                continue
            retained.append(message.copy(time=pending))
            pending = 0
        if pending:
            retained.append(mido.MetaMessage("end_of_track", time=pending))
        track[:] = retained
    midi.tracks[0][0:0] = [_message(key, value) for key, value in changed.items()
                           if key not in seen and value]


def edit_metadata(document: WorkingMidi, changes: Mapping[str, str]) -> bool:
    """Skip serialization entirely for a no-op; otherwise use existing transaction."""
    midi = mido.MidiFile(str(document.working_path))
    effective = _changes(midi, changes)
    if not effective:
        return False
    return document.edit(
        lambda candidate: update_metadata(
            candidate, effective
        ),
        label="Edit Composition Metadata",
    )
