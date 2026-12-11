"""Fault injection for rollback and bounded failure reporting."""
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QApplication
from midi_studio.midi.inspection import _value_edit as edit
from midi_studio.render import batch_runner as batch
from midi_studio.score.consonance import consonance_profiles


@pytest.mark.parametrize("failure", [RuntimeError("verification"), KeyboardInterrupt()])
def test_payload_rollback(failure, monkeypatch):
    original = NS(copy=lambda **kw: NS(**kw))
    track = [original]
    midi = NS(tracks=[track])
    def fail(_):
        assert track[0].value == 42
        raise failure
    monkeypatch.setattr(edit, "inspect_midi", fail)
    with pytest.raises(type(failure)) as caught:
        edit.apply_inventory_value(midi, NS(identity=(0, 0)), "value", 42, None, "mismatch")
    assert caught.value is failure
    assert track[0] is original


@pytest.mark.parametrize("stage", ["cancel", "job", "finish"])
def test_cleanup_failure_is_reported(stage, tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    runner = batch.BatchRenderRunner()
    logs, finished, jobs = [], [], []
    runner.log_line.connect(logs.append)
    runner.batch_finished.connect(finished.append)
    runner.job_finished.connect(lambda name, ok: jobs.append((name, ok)))
    blocked = tmp_path / "blocked.wav"
    good = tmp_path / "good.tmp"
    missing = tmp_path / "missing.tmp"
    blocked.touch(); good.touch()
    unlink = batch.os.unlink
    def fail(path, *args, **kwargs):
        if str(path) == str(blocked):
            raise PermissionError("injected cleanup failure")
        return unlink(path, *args, **kwargs)
    runner._running = True
    runner._tmpfiles = [str(good), str(missing)]
    if stage == "finish":
        runner._tmpfiles.insert(0, str(blocked))
    with monkeypatch.context() as m:
        m.setattr(batch.os, "unlink", fail)
        if stage == "cancel":
            runner._cur_temp = str(blocked)
            runner._finish_cancelled()
        elif stage == "job":
            runner._complete_job(NS(midi_path="synthetic", final_path="unused"), True, str(blocked))
        else:
            runner._finish("Done.")
    assert blocked.exists() and not good.exists()
    assert sum("Temporary cleanup failed" in line for line in logs) == 1
    assert finished == ["Cancelled." if stage == "cancel" else "Done."]
    assert jobs == ([("synthetic", True)] if stage == "job" else [])
    assert not runner.is_running and not runner._tmpfiles


def test_consonance_failure_is_bounded(caplog):
    rows = [NS(vertical=NS(start_tick=i*240, end_tick=(i+1)*240,
            pitches=p, pitch_classes=tuple(sorted({x%12 for x in p})), bass_pitch=min(p)))
            for i,p in enumerate([(60,61), (60,66)])]
    with patch("music21.chord.Chord", side_effect=ValueError("injected")):
        result = consonance_profiles(NS(observations=rows), [(0,480)], 480)[0]
    assert result["unknown_share"] == 1
    assert result["dissonant_share"] == 0
    assert sum("Consonance classification unavailable" in r.message for r in caplog.records) == 1
