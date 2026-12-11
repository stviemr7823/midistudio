"""Discovery contract tests, independent of installed native libraries."""
from pathlib import Path
from unittest.mock import Mock
import pytest
from midi_studio import platform_env as env

@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(env, "IS_MACOS", False)
    monkeypatch.setattr(env, "IS_LINUX", True)
    monkeypatch.setattr(env, "_frozen_bundle_dir", lambda: None)


def test_logical_library_first(linux, monkeypatch):
    finder = Mock(return_value="resolved.so")
    loader = Mock(side_effect=AssertionError("fallback not needed"))
    monkeypatch.setattr(env.ctypes.util, "find_library", finder)
    monkeypatch.setattr(env.ctypes, "CDLL", loader)
    assert env.find_libfluidsynth() == "resolved.so"
    finder.assert_called_once_with("fluidsynth")
    loader.assert_not_called()


def test_soname_fallback(linux, monkeypatch):
    monkeypatch.setattr(env.ctypes.util, "find_library", lambda name: None)
    loader = Mock(side_effect=[OSError("missing"), object()])
    monkeypatch.setattr(env.ctypes, "CDLL", loader)
    assert env.find_libfluidsynth() == "libfluidsynth.so.2"
    assert [c.args[0] for c in loader.call_args_list] == ["libfluidsynth.so.3", "libfluidsynth.so.2"]


def test_no_library(linux, monkeypatch):
    monkeypatch.setattr(env.ctypes.util, "find_library", lambda name: None)
    loader = Mock(side_effect=OSError("missing"))
    monkeypatch.setattr(env.ctypes, "CDLL", loader)
    assert env.find_libfluidsynth() is None
    assert loader.call_count == 3


def test_macos_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(env, "IS_MACOS", True)
    monkeypatch.setattr(env, "_frozen_bundle_dir", lambda: None)
    library = tmp_path / "libfluidsynth.dylib"
    library.touch()
    monkeypatch.setattr(env, "_MACOS_LIB_CANDIDATES", (str(library),))
    assert env.find_libfluidsynth() == str(library)
    library.unlink()
    monkeypatch.setattr(env.ctypes.util, "find_library", lambda name: "fallback.dylib")
    assert env.find_libfluidsynth() == "fallback.dylib"


def test_soundfont_directories(monkeypatch, tmp_path):
    monkeypatch.setattr(env, "__file__", str(tmp_path / "midi_studio" / "platform_env.py"))
    plural = tmp_path / "soundfonts"; singular = tmp_path / "soundfont"
    plural.mkdir(); singular.mkdir()
    legacy = singular / "legacy.sf2"; legacy.touch()
    assert env.bundled_soundfont() == str(legacy)
    preferred = plural / "preferred.sf3"; preferred.touch()
    assert env.bundled_soundfont() == str(preferred)
    preferred.unlink(); legacy.unlink()
    (plural / "not-a-file.sf2").mkdir()
    assert env.bundled_soundfont() is None
