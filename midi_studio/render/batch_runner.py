"""QProcess batch renderer for FluidSynth CLI + optional ffmpeg/lame MP3 encoding."""

from __future__ import annotations

import os
import shlex
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QProcess, Signal

from midi_studio.models import RenderOptions, SynthConfig
from midi_studio.engine.acoustic_checks import run_acoustic_checks
from midi_studio.engine.diagnostics import Diagnostic
from midi_studio.audio.dry_wav_cache import DryWavCache
from midi_studio.audio.polyphony import capacity_config, file_capacity_config
from midi_studio.audio.wav_io import read_wav_float64
from midi_studio.models import MidiDocument, RenderOptions, SynthConfig
from midi_studio.platform_env import find_fluidsynth_cli, find_mp3_encoder

FILE_TYPES: dict[str, str] = {
    "wav": "wav",
    "flac": "flac",
    "oga": "oga",
    "aiff": "aiff",
    "au": "au",
    "w64": "w64",
    "caf": "caf",
    "raw": "raw",
}

MP3_QUALITY: dict[str, tuple[str, int]] = {
    "VBR V0 (best, ~245 kbps)": ("vbr", 0),
    "VBR V2 (~190 kbps)": ("vbr", 2),
    "VBR V4 (~165 kbps)": ("vbr", 4),
    "CBR 128 kbps": ("cbr", 128),
    "CBR 192 kbps": ("cbr", 192),
    "CBR 256 kbps": ("cbr", 256),
    "CBR 320 kbps": ("cbr", 320),
}

SAMPLE_FORMATS: list[str] = ["s16", "s24", "s32", "float", "double", "s8"]

INTERP: dict[str, Optional[int]] = {
    "Default (4th order)": None,
    "None": 0,
    "Linear": 1,
    "4th order": 4,
    "7th order": 7,
}


@dataclass(slots=True)
class _QueuedJob:
    midi_path: str
    fs_args: list[str]
    final_path: str
    render_path: str


class BatchRenderRunner(QObject):
    """Runs a queue of MIDI renders via QProcess without blocking the UI thread."""

    log_line = Signal(str)
    progress_changed = Signal(int, int)  # completed, total
    job_finished = Signal(str, bool)     # midi_path, success
    batch_finished = Signal(str)         # summary message
    running_changed = Signal(bool)
    acoustic_ready = Signal(str, list)  # midi_path, list[Diagnostic]

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._proc: Optional[QProcess] = None
        self._queue: list[_QueuedJob] = []
        self._tmpfiles: list[str] = []
        self._cur_temp: Optional[str] = None
        self._total: int = 0
        self._completed: int = 0
        self._active_options: Optional[RenderOptions] = None
        self._fs_bin: str = "fluidsynth"
        self.dry_wav_cache: Optional[DryWavCache] = None
        self._active_doc: Optional[MidiDocument] = None
        self.active_source_path: Optional[Path] = None

    @property
    def is_running(self) -> bool:
        return self._proc is not None

    def set_active_document(self, doc: Optional[MidiDocument]) -> None:
        self._active_doc = doc

    # ── Command construction ──────────────────────────────────────────────────

    @staticmethod
    def build_args(
        midi_path: str,
        synth: SynthConfig,
        opts: RenderOptions,
        interp_file: Optional[str] = None,
        default_output_dir: Optional[str] = None,
    ) -> tuple[list[str], str, str]:
        """Return (fluidsynth_args, final_output_path, render_target_path)."""
        is_mp3 = opts.file_type == "mp3"
        ext = "mp3" if is_mp3 else FILE_TYPES[opts.file_type]
        out_dir = opts.out_dir.strip() or default_output_dir or str(Path(midi_path).parent)
        final = str(Path(out_dir) / f"{Path(midi_path).stem}{opts.suffix.strip()}.{ext}")
        render = final

        ftype = opts.file_type
        sfmt = opts.sample_format
        endian = opts.endian

        if is_mp3:
            _, encoder_kind = find_mp3_encoder()
            render = str(
                Path(tempfile.gettempdir())
                / f"midistudio_{os.getpid()}_{Path(midi_path).stem}.wav"
            )
            ftype = "wav"
            endian = "auto"
            sfmt = "float" if encoder_kind == "ffmpeg" else "s16"

        args: list[str] = [
            "-ni", "-q",
            "-r", str(synth.sample_rate),
            "-g", f"{synth.gain:g}",
            "-T", ftype,
            "-O", sfmt,
            "-E", endian,
            "-F", render,
        ]

        args += ["-R", "1" if synth.reverb.enabled else "0"]
        if synth.reverb.enabled:
            args += [
                "-o", f"synth.reverb.room-size={synth.reverb.room_size:g}",
                "-o", f"synth.reverb.damp={synth.reverb.damping:g}",
                "-o", f"synth.reverb.width={synth.reverb.width:g}",
                "-o", f"synth.reverb.level={synth.reverb.level:g}",
            ]

        args += ["-C", "1" if synth.chorus.enabled else "0"]
        if synth.chorus.enabled:
            args += [
                "-o", f"synth.chorus.nr={synth.chorus.voices:g}",
                "-o", f"synth.chorus.level={synth.chorus.level:g}",
                "-o", f"synth.chorus.speed={synth.chorus.speed_hz:g}",
                "-o", f"synth.chorus.depth={synth.chorus.depth_ms:g}",
            ]

        args += [
            "-o", f"synth.polyphony={synth.polyphony}",
            "-o", f"synth.midi-bank-select={synth.bank_mode}",
            "-o", f"synth.min-note-length={synth.min_note_length_ms}",
            "-o", f"synth.midi-channels={synth.midi_channels}",
            "-o", f"synth.dynamic-sample-loading={'1' if synth.dynamic_sample_loading else '0'}",
        ]

        if opts.verbose:
            args.append("-v")
        if interp_file:
            args += ["-f", interp_file]
        if opts.extra_args.strip():
            args += shlex.split(opts.extra_args)

        return args + list(synth.soundfonts) + [midi_path], final, render

    @staticmethod
    def build_mp3_command(
        src_wav: str,
        dst_mp3: str,
        quality_label: str,
    ) -> tuple[str, list[str]]:
        encoder_path, encoder_kind = find_mp3_encoder()
        if not encoder_kind or not encoder_path:
            raise RuntimeError("No MP3 encoder (ffmpeg or lame) found.")
        mode, val = MP3_QUALITY[quality_label]
        if encoder_kind == "ffmpeg":
            q = ["-q:a", str(val)] if mode == "vbr" else ["-b:a", f"{val}k"]
            return encoder_path, [
                "-y", "-hide_banner", "-loglevel", "error",
                "-i", src_wav,
                "-codec:a", "libmp3lame",
                *q,
                dst_mp3,
            ]
        q = ["-V", str(val)] if mode == "vbr" else ["-b", str(val)]
        return encoder_path, ["--silent", *q, src_wav, dst_mp3]

    def _default_output_dir(self, midi_path: str) -> Optional[str]:
        if self._active_doc is not None and self.active_source_path is not None:
            if Path(midi_path).resolve() == Path(self._active_doc.filepath).resolve():
                return str(self.active_source_path.parent)
        return None

    def _capacity_config(self, midi_path, synth):
        doc = self._active_doc
        if (doc is not None and doc.activity is not None
                and Path(midi_path).resolve() == Path(doc.filepath).resolve()):
            return capacity_config(synth, doc.activity)
        return file_capacity_config(synth, midi_path)

    def preview_command(
        self,
        midi_path: str,
        synth: SynthConfig,
        opts: RenderOptions,
    ) -> list[str]:
        """Return formatted shell command lines for the first MIDI file."""
        try:
            effective = self._capacity_config(midi_path, synth)
        except Exception as exc:
            return [f"Cannot inspect MIDI for rendering: {exc}"]
        args, final, render = self.build_args(
            midi_path, effective, opts, interp_file=None,
            default_output_dir=self._default_output_dir(midi_path),
        )
        lines = ["$ fluidsynth " + shlex.join(args)]
        if render != final:
            prog, cargs = self.build_mp3_command(render, final, opts.mp3_quality_label)
            lines.append(f"$ {Path(prog).name} " + shlex.join(cargs))
        return lines

    # ── Execution lifecycle ───────────────────────────────────────────────────

    def start_batch(
        self,
        midi_paths: list[str],
        synth: SynthConfig,
        opts: RenderOptions,
    ) -> bool:
        if self.is_running:
            return False

        fs_bin = find_fluidsynth_cli()
        if not fs_bin:
            self.log_line.emit("Error: fluidsynth was not found on PATH.")
            return False

        if opts.file_type == "mp3" and find_mp3_encoder()[0] is None:
            self.log_line.emit("Error: MP3 output requires ffmpeg or lame.")
            return False

        if opts.out_dir.strip():
            os.makedirs(opts.out_dir.strip(), exist_ok=True)

        try:
            capacities = [self._capacity_config(m, synth) for m in midi_paths]
        except Exception as exc:
            self.log_line.emit(f"Cannot inspect MIDI for rendering: {exc}")
            return False

        interp_file = self._make_interp_file(opts.interp_label)
        self._active_options = opts
        self._fs_bin = fs_bin
        self._queue = [
            _QueuedJob(m, *self.build_args(
                m, effective, opts, interp_file,
                default_output_dir=self._default_output_dir(m),
            ))
            for m, effective in zip(midi_paths, capacities)
        ]
        for m, effective in zip(midi_paths, capacities):
            self.log_line.emit(f"{Path(m).name}: render voice capacity {effective.polyphony}")
        self._total = len(self._queue)
        self._completed = 0
        self.progress_changed.emit(0, self._total)
        self.running_changed.emit(True)
        self._next_job()
        return True

    def cancel(self) -> None:
        self._queue.clear()
        if self._proc:
            proc = self._proc
            self._proc = None
            proc.kill()
            if not proc.waitForFinished(1000):
                if proc.state() != QProcess.ProcessState.NotRunning:
                    self._proc = proc
                    self.log_line.emit("Cancellation pending; wait for the render process to stop.")
                    return
        if self._cur_temp and os.path.exists(self._cur_temp):
            try:
                os.unlink(self._cur_temp)
            except OSError:
                pass
        self._cur_temp = None
        self._finish("Cancelled.")

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _make_interp_file(self, interp_label: str) -> Optional[str]:
        level = INTERP.get(interp_label)
        if level is None:
            return None
        tmp = tempfile.NamedTemporaryFile("w", suffix=".cfg", delete=False)
        tmp.write(f"interp {level}\n")
        tmp.close()
        self._tmpfiles.append(tmp.name)
        return tmp.name

    def _run_process(self, program: str, args: list[str], on_done) -> None:
        proc = QProcess(self)
        self._proc = proc
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(
            lambda: self.log_line.emit(
                bytes(proc.readAllStandardOutput()).decode(errors="replace").rstrip()
            )
        )
        proc.finished.connect(
            lambda code, _status: self._proc is proc and on_done(code)
        )

        def _on_error(err: QProcess.ProcessError) -> None:
            self.log_line.emit(f"Process error: {err}")
            if err == QProcess.ProcessError.FailedToStart and self._proc is proc:
                on_done(-1)

        proc.errorOccurred.connect(_on_error)
        proc.start(program, args)

    def _next_job(self) -> None:
        if not self._queue:
            self._finish("Done.")
            return

        job = self._queue.pop(0)
        self.log_line.emit(f"\n== {Path(job.midi_path).name} -> {job.final_path}")
        self._cur_temp = job.render_path if job.render_path != job.final_path else None
        self._run_process(
            self._fs_bin,
            job.fs_args,
            lambda code: self._on_rendered(code, job),
        )

    def _on_rendered(self, code: int, job: _QueuedJob) -> None:
        if code != 0:
            self.log_line.emit(f"fluidsynth exited with code {code}")
            self._complete_job(job, success=False, temp=self._cur_temp)
        elif job.render_path == job.final_path:
            self.log_line.emit("OK")
            self._complete_job(job, success=True)
        else:
            self.log_line.emit("Encoding MP3...")
            assert self._active_options is not None
            try:
                prog, args = self.build_mp3_command(
                    job.render_path,
                    job.final_path,
                    self._active_options.mp3_quality_label,
                )
            except RuntimeError as exc:
                self.log_line.emit(str(exc))
                self._complete_job(job, success=False, temp=job.render_path)
                return
            self._run_process(prog, args, lambda c: self._on_encoded(c, job))

    def _on_encoded(self, code: int, job: _QueuedJob) -> None:
        ok = code == 0
        self.log_line.emit("OK" if ok else f"MP3 encoder exited with code {code}")
        self._complete_job(job, success=ok, temp=job.render_path)

    def _complete_job(
        self,
        job: _QueuedJob,
        success: bool,
        temp: Optional[str] = None,
    ) -> None:
        if temp and os.path.exists(temp):
            try:
                os.unlink(temp)
            except OSError:
                pass
        self._cur_temp = None
        if success and self._active_options is not None and self._active_options.file_type == "wav":
            wav_file = Path(job.final_path)
            if wav_file.is_file():
                # Populate dry WAV cache entry if configured
                if self.dry_wav_cache is not None:
                    key = self.dry_wav_cache.make_key(
                        midi_path=Path(job.midi_path),
                        soundfonts=(),
                        sample_rate=44100,
                        channels=2,
                        extra_params={"rendered_from_batch": True},
                    )
                    cached_dry = self.dry_wav_cache.path_for_key(key)
                    if not cached_dry.exists():
                        try:
                            shutil.copy2(wav_file, cached_dry)
                        except OSError:
                            pass
                self.analyze_rendered_wav(job.midi_path, wav_file)
        self._completed += 1
        self.progress_changed.emit(self._completed, self._total)
        self.job_finished.emit(job.midi_path, success)
        self._next_job()

    def analyze_rendered_wav(self, midi_path: str, wav_path: Path) -> None:
        """Read a rendered WAV without modifying it and emit acoustic diagnostics."""
        if not wav_path.is_file():
            return
        samples, sr = read_wav_float64(wav_path)
        doc = self._active_doc
        if doc is not None and Path(midi_path).resolve() != Path(doc.filepath).resolve():
            doc = None
        diags = run_acoustic_checks(samples, sr, doc=doc)
        self.acoustic_ready.emit(midi_path, diags)

    def _finish(self, msg: str) -> None:
        self._proc = None
        for path in self._tmpfiles:
            try:
                os.unlink(path)
            except OSError:
                pass
        self._tmpfiles.clear()
        self.log_line.emit(msg)
        self.running_changed.emit(False)
        self.batch_finished.emit(msg)