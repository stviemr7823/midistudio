"""Effective playback/render voice capacity; stored preferences remain unchanged."""
from dataclasses import replace
from midi_studio.midi.source import extract_midi
from midi_studio.score.note_activity import measure_note_activity

MAX_VOICES = 65535


def effective_polyphony(configured: int, peak: int) -> int:
    return min(MAX_VOICES, max(1, configured, 4 * peak))


def capacity_config(config, activity):
    peak = activity.peak_polyphony if activity is not None else 0
    return replace(config, polyphony=effective_polyphony(config.polyphony, peak))


def file_capacity_config(config, path):
    return capacity_config(config, measure_note_activity(extract_midi(path).notes))
