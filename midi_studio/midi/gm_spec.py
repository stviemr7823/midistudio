"""General MIDI Level 1 specification (0-indexed program numbers)."""

from __future__ import annotations

GM_INSTRUMENTS: dict[int, str] = {
    0: "Acoustic Grand Piano", 1: "Bright Acoustic Piano",
    2: "Electric Grand Piano", 3: "Honky-Tonk Piano",
    4: "Electric Piano 1", 5: "Electric Piano 2",
    6: "Harpsichord", 7: "Clavinet",
    8: "Celesta", 9: "Glockenspiel",
    10: "Music Box", 11: "Vibraphone",
    12: "Marimba", 13: "Xylophone",
    14: "Tubular Bells", 15: "Dulcimer",
    16: "Drawbar Organ", 17: "Percussive Organ",
    18: "Rock Organ", 19: "Church Organ",
    20: "Reed Organ", 21: "Accordion",
    22: "Harmonica", 23: "Tango Accordion",
    24: "Nylon Guitar", 25: "Steel Guitar",
    26: "Jazz Guitar", 27: "Clean Guitar",
    28: "Muted Guitar", 29: "Overdriven Guitar",
    30: "Distortion Guitar", 31: "Guitar Harmonics",
    32: "Acoustic Bass", 33: "Electric Bass (finger)",
    34: "Electric Bass (pick)", 35: "Fretless Bass",
    36: "Slap Bass 1", 37: "Slap Bass 2",
    38: "Synth Bass 1", 39: "Synth Bass 2",
    40: "Violin", 41: "Viola",
    42: "Cello", 43: "Contrabass",
    44: "Tremolo Strings", 45: "Pizzicato Strings",
    46: "Orchestral Harp", 47: "Timpani",
    48: "String Ensemble 1", 49: "String Ensemble 2",
    50: "Synth Strings 1", 51: "Synth Strings 2",
    52: "Choir Aahs", 53: "Voice Oohs",
    54: "Synth Voice", 55: "Orchestra Hit",
    56: "Trumpet", 57: "Trombone",
    58: "Tuba", 59: "Muted Trumpet",
    60: "French Horn", 61: "Brass Section",
    62: "Synth Brass 1", 63: "Synth Brass 2",
    64: "Soprano Sax", 65: "Alto Sax",
    66: "Tenor Sax", 67: "Baritone Sax",
    68: "Oboe", 69: "English Horn",
    70: "Bassoon", 71: "Clarinet",
    72: "Piccolo", 73: "Flute",
    74: "Recorder", 75: "Pan Flute",
    76: "Blown Bottle", 77: "Shakuhachi",
    78: "Whistle", 79: "Ocarina",
    80: "Square Lead", 81: "Sawtooth Lead",
    82: "Calliope Lead", 83: "Chiff Lead",
    84: "Charang Lead", 85: "Voice Lead",
    86: "Fifths Lead", 87: "Bass + Lead",
    88: "New Age Pad", 89: "Warm Pad",
    90: "Polysynth Pad", 91: "Choir Pad",
    92: "Bowed Pad", 93: "Metallic Pad",
    94: "Halo Pad", 95: "Sweep Pad",
    96: "Rain", 97: "Soundtrack",
    98: "Crystal", 99: "Atmosphere",
    100: "Brightness", 101: "Goblins",
    102: "Echoes", 103: "Sci-fi",
    104: "Sitar", 105: "Banjo",
    106: "Shamisen", 107: "Koto",
    108: "Kalimba", 109: "Bagpipe",
    110: "Fiddle", 111: "Shanai",
    112: "Tinkle Bell", 113: "Agogo",
    114: "Steel Drums", 115: "Woodblock",
    116: "Taiko Drum", 117: "Melodic Tom",
    118: "Synth Drum", 119: "Reverse Cymbal",
    120: "Guitar Fret Noise", 121: "Breath Noise",
    122: "Seashore", 123: "Bird Tweet",
    124: "Telephone Ring", 125: "Helicopter",
    126: "Applause", 127: "Gunshot",
}

GM_FAMILIES: dict[str, range] = {
    "Piano": range(0, 8),
    "Chromatic Perc": range(8, 16),
    "Organ": range(16, 24),
    "Guitar": range(24, 32),
    "Bass": range(32, 40),
    "Strings": range(40, 48),
    "Ensemble": range(48, 56),
    "Brass": range(56, 64),
    "Reed": range(64, 72),
    "Pipe": range(72, 80),
    "Synth Lead": range(80, 88),
    "Synth Pad": range(88, 96),
    "Synth Effects": range(96, 104),
    "Ethnic": range(104, 112),
    "Percussive": range(112, 120),
    "Sound Effects": range(120, 128),
}

GM_PERCUSSION: dict[int, str] = {
    35: "Bass Drum 2", 36: "Bass Drum 1",
    37: "Side Stick", 38: "Snare Drum 1",
    39: "Hand Clap", 40: "Snare Drum 2",
    41: "Low Tom 2", 42: "Closed Hi-hat",
    43: "Low Tom 1", 44: "Pedal Hi-hat",
    45: "Mid Tom 2", 46: "Open Hi-hat",
    47: "Mid Tom 1", 48: "High Tom 2",
    49: "Crash Cymbal 1", 50: "High Tom 1",
    51: "Ride Cymbal 1", 52: "Chinese Cymbal",
    53: "Ride Bell", 54: "Tambourine",
    55: "Splash Cymbal", 56: "Cowbell",
    57: "Crash Cymbal 2", 58: "Vibra Slap",
    59: "Ride Cymbal 2", 60: "High Bongo",
    61: "Low Bongo", 62: "Mute High Conga",
    63: "Open High Conga", 64: "Low Conga",
    65: "High Timbale", 66: "Low Timbale",
    67: "High Agogo", 68: "Low Agogo",
    69: "Cabasa", 70: "Maracas",
    71: "Short Whistle", 72: "Long Whistle",
    73: "Short Guiro", 74: "Long Guiro",
    75: "Claves", 76: "High Wood Block",
    77: "Low Wood Block", 78: "Mute Cuica",
    79: "Open Cuica", 80: "Mute Triangle",
    81: "Open Triangle",
}

_NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def instrument_name(program: int) -> str:
    return GM_INSTRUMENTS.get(program, f"Program {program}")


def instrument_family(program: int) -> str:
    for family, rng in GM_FAMILIES.items():
        if program in rng:
            return family
    return "Unknown"


def percussion_name(note: int) -> str:
    return GM_PERCUSSION.get(note, f"Perc {note}")


def is_percussion_channel(channel: int) -> bool:
    return channel == 9


def midi_note_name(note: int) -> str:
    if not 0 <= note <= 127:
        return str(note)
    return f"{_NOTE_NAMES[note % 12]}{(note // 12) - 1}"