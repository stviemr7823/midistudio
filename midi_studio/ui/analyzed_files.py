"""Bounded history of successfully prepared public MIDI paths.

This is administrative history, not a cache-validity authority.
"""
from pathlib import Path

KEY = "analysis/recent_analyzed_files"
LIMIT = 25


def analyzed_files(settings):
    value = settings.value(KEY, [])
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    result = []
    for path in value:
        if isinstance(path, str) and path and path not in result:
            result.append(path)
            if len(result) == LIMIT:
                break
    return result


def remember_analyzed_file(settings, path):
    name = str(Path(path).absolute())
    result = [name] + [item for item in analyzed_files(settings) if item != name]
    settings.setValue(KEY, result[:LIMIT])
    settings.sync()
