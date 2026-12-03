"""Shared data models for MIDI Studio."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np

from midi_studio.midi.measure_map import MeasureMap
from midi_studio.score.note_activity import NoteActivity
from midi_studio.score.melodic_measurement import MelodicMeasurement

from midi_studio.midi.models import (
    NOTE_DTYPE,
    empty_notes_array,
    NoteEvent,
    TempoPoint,
    TimeSig,
    KeySig,
)



from midi_studio.score.models import (
    SectionSummary,
    ChannelSummary,
)



from midi_studio.score.models import MidiDocument


from midi_studio.audio.models import (
    PresetEntry,
    SoundFontStack,
    ReverbConfig,
    ChorusConfig,
    SynthConfig,
    RenderOptions,
)
