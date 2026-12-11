"""Process lifecycle witnesses; no audio hardware or encoder needed."""
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QProcess
from PySide6.QtWidgets import QApplication
from midi_studio.render.batch_runner import BatchRenderRunner, _QueuedJob


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def until(app, predicate, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        if predicate():
            return
        time.sleep(0.005)
    pytest.fail("Timed out waiting for process lifecycle")


def prepare(runner, jobs, program=sys.executable):
    runner._running = True
    runner._fs_bin = program
    runner._queue = list(jobs)
    runner._total = len(jobs)
    runner._completed = 0
    runner._next_job()


def job(name, code="pass", temporary=None):
    final = name + ".wav"
    return _QueuedJob(name, ["-c", code], final, str(temporary) if temporary else final)


def test_repeated_completion_disposes_processes(app):
    runner = BatchRenderRunner()
    outcomes, batches = [], []
    runner.job_finished.connect(lambda name, ok: outcomes.append((name, ok)))
    runner.batch_finished.connect(batches.append)
    for _ in range(3):
        prepare(runner, [job("first"), job("second", "raise SystemExit(7)")])
        until(app, lambda: not runner.is_running and not runner.findChildren(QProcess))
    assert outcomes == [("first", True), ("second", False)] * 3
    assert batches == ["Done."] * 3


def test_failed_start_disposes_process(app, tmp_path):
    runner = BatchRenderRunner()
    outcomes, batches = [], []
    runner.job_finished.connect(lambda name, ok: outcomes.append((name, ok)))
    runner.batch_finished.connect(batches.append)
    prepare(runner, [job("missing"), job("also_missing")], str(tmp_path / "missing-executable"))
    until(app, lambda: not runner.is_running and not runner.findChildren(QProcess))
    assert outcomes == [("missing", False), ("also_missing", False)]
    assert batches == ["Done."]


@pytest.mark.parametrize("wait_started", [False, True])
def test_cancellation_does_not_advance_queue(app, tmp_path, wait_started):
    runner = BatchRenderRunner()
    outcomes, batches, running = [], [], []
    runner.job_finished.connect(lambda name, ok: outcomes.append((name, ok)))
    runner.batch_finished.connect(batches.append)
    runner.running_changed.connect(running.append)
    staging = tmp_path / "partial.wav"
    staging.write_bytes(b"temporary")
    spec = tmp_path / "spec.json"
    spec.write_text("{}")
    runner._tmpfiles.append(str(spec))
    prepare(runner, [job("slow", "import time; time.sleep(60)", staging), job("never")])
    if wait_started:
        until(app, lambda: runner._proc.state() == QProcess.ProcessState.Running)
    proc = runner._proc
    runner.cancel()
    runner.cancel()
    until(app, lambda: not runner.is_running and not runner.findChildren(QProcess))
    assert outcomes == []
    assert batches == ["Cancelled."]
    assert running == [False]
    assert not staging.exists() and not spec.exists()
    assert runner._queue == [] and runner._proc is None
    runner.cancel()  # Idle cancellation is a no-op.
    assert batches == ["Cancelled."]
    prepare(runner, [job("restart")])
    until(app, lambda: not runner.is_running and not runner.findChildren(QProcess))
    assert outcomes == [("restart", True)]
    assert batches == ["Cancelled.", "Done."]


def test_encoder_transition_disposes_both_processes(app, tmp_path, monkeypatch):
    from types import SimpleNamespace
    runner = BatchRenderRunner()
    outcomes = []
    runner.job_finished.connect(lambda name, ok: outcomes.append((name, ok)))
    runner._active_options = SimpleNamespace(file_type="mp3", mp3_quality_label="test")
    temporary = tmp_path / "temporary.wav"
    temporary.write_bytes(b"temporary")
    monkeypatch.setattr(runner, "build_mp3_command", lambda *args: (sys.executable, ["-c", "pass"]))
    prepare(runner, [job("encode", temporary=temporary)])
    until(app, lambda: not runner.is_running and not runner.findChildren(QProcess))
    assert outcomes == [("encode", True)]
    assert not temporary.exists()
