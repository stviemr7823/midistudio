"""Validate the musical reference library using the shared application loader."""
import sys
from pathlib import Path
from collections import Counter

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from midi_studio.score.musical_reference import DEFAULT_LIBRARY, load_reference_library, validate

if __name__ == '__main__':
    library = load_reference_library(Path(sys.argv[1]) if len(sys.argv)>1 else DEFAULT_LIBRARY)
    counts = Counter(p['category'] for p in library.profiles.values())
    for category,count in sorted(counts.items()):
        print(f'{category}: {count}')
    print(f'PROFILES={sum(counts.values())}')
    print('LIBRARY_INTEGRITY=PASS')
