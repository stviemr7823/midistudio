import unittest
from pathlib import Path
from midi_studio.ui.analyzed_files import KEY, LIMIT, analyzed_files, remember_analyzed_file


class Settings:
    def __init__(self, value=None):
        self.data = {KEY: value}
        self.synced = False

    def value(self, key, default):
        return self.data.get(key, default)

    def setValue(self, key, value):
        self.data[key] = value

    def sync(self):
        self.synced = True


class AnalyzedFilesTests(unittest.TestCase):
    def test_empty_and_invalid_settings(self):
        for value in (None, 3, [], [None, 3, ""]):
            self.assertEqual(analyzed_files(Settings(value)), [])

    def test_absolute_path_and_reopen_order(self):
        settings = Settings()
        for path in ('a.mid', 'b.mid', 'a.mid'):
            remember_analyzed_file(settings, path)
        self.assertEqual(analyzed_files(settings), [str(Path(p).absolute()) for p in ('a.mid', 'b.mid')])
        self.assertTrue(settings.synced)

    def test_bounded_history(self):
        settings = Settings()
        for index in range(LIMIT + 4):
            remember_analyzed_file(settings, f'{index}.mid')
        self.assertEqual(len(analyzed_files(settings)), LIMIT)
        self.assertEqual(analyzed_files(settings)[-1], str(Path('4.mid').absolute()))

    def test_single_string_and_duplicate_recovery(self):
        self.assertEqual(analyzed_files(Settings('/a.mid')), ['/a.mid'])
        self.assertEqual(analyzed_files(Settings(['/a.mid', '/a.mid', '/b.mid'])), ['/a.mid', '/b.mid'])
