"""On-demand dry acoustic realization of MIDI evidence.

Symbolic analysis does not depend on this module.
No playback, export, normalization or post-processing
is performed here.
"""
from __future__ import annotations

import math
import subprocess

from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from midi_studio.audio.models import SynthConfig
from midi_studio.audio.render_identity import (
    DryRenderIdentity,
    DryRenderSettings,
    identify_dry_render,
)
from midi_studio.audio.dry_wav_cache import (
    AnalyticalRenderCache,
    AnalyticalCacheResult,
)
from midi_studio.platform_env import find_fluidsynth_cli
from midi_studio.render.batch_runner import BatchRenderRunner


class AnalyticalRenderError(RuntimeError):
    """Rendering failed before valid audio was published."""


@dataclass(frozen=True, slots=True)
class AnalyticalRealization:
    identity: DryRenderIdentity
    cached: AnalyticalCacheResult
    identification_seconds: float
    rendering_seconds: float
    total_seconds: float

    @property
    def audio_path(self):
        return self.cached.audio_path

    @property
    def cache_hit(self):
        return self.cached.cache_hit

    @property
    def duration_seconds(self):
        return self.cached.evidence.duration_seconds


def renderer_version(executable: str) -> str:
    """Obtain the version from the selected executable."""

    try:
        p = subprocess.run(
            [executable, "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AnalyticalRenderError(
            f"Cannot identify FluidSynth: {exc}"
        ) from exc

    version = p.stdout.strip()

    if p.returncode != 0 or not version:
        raise AnalyticalRenderError(
            "FluidSynth version query failed"
        )

    return version


def build_analytical_command(
    executable: str,
    identity: DryRenderIdentity,
    destination: Path,
) -> list[str]:
    """Reuse the existing renderer's command construction."""

    destination = Path(destination).resolve()

    options = DryRenderSettings.render_options(
        destination.parent,
        "-analysis",
    )

    args, _, target = BatchRenderRunner.build_args(
        identity.midi.path,
        identity.synth_config(),
        options,
    )

    if args.count("-F") != 1:
        raise AnalyticalRenderError(
            "Unexpected render target configuration"
        )

    position = args.index("-F") + 1

    if args[position] != target:
        raise AnalyticalRenderError(
            "Inconsistent render target"
        )

    args[position] = str(destination)

    return [str(executable), *args]


class AnalyticalRenderer:
    """Synchronous analytical rendering service.

    Intended for a worker or headless analytical operation,
    not direct execution on the GUI event thread.
    """

    def __init__(
        self,
        cache_dir: Path,
        *,
        executable: str | None = None,
        timeout_seconds: float = 600,
    ):
        if (
            not math.isfinite(timeout_seconds)
            or timeout_seconds <= 0
        ):
            raise ValueError("Invalid rendering timeout")

        selected = executable or find_fluidsynth_cli()

        if not selected:
            raise AnalyticalRenderError(
                "FluidSynth executable not found"
            )

        self.executable = str(selected)
        self.timeout_seconds = timeout_seconds
        self.cache = AnalyticalRenderCache(cache_dir)

    def realize(
        self,
        midi_path: Path,
        synth: SynthConfig,
    ) -> AnalyticalRealization:
        started = perf_counter()

        version = renderer_version(self.executable)

        identity = identify_dry_render(
            midi_path,
            synth,
            version,
        )

        identification_seconds = perf_counter() - started
        rendering_seconds = 0.0

        def render(destination):
            nonlocal rendering_seconds

            command = build_analytical_command(
                self.executable,
                identity,
                destination,
            )

            render_started = perf_counter()

            # Retain diagnostics on failure without placing
            # potentially large process output in memory.
            diagnostic = destination.parent / "render.log"

            try:
                with diagnostic.open("wb") as log:
                    p = subprocess.run(
                        command,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        timeout=self.timeout_seconds,
                        check=False,
                    )

                if p.returncode != 0:
                    with diagnostic.open("rb") as f:
                        f.seek(
                            max(0,diagnostic.stat().st_size-8192)
                        )
                        message = f.read().decode(
                            "utf-8", errors="replace"
                        )

                    raise AnalyticalRenderError(
                        f"FluidSynth exit {p.returncode}: "
                        f"{message}"
                    )

                if not destination.is_file():
                    raise AnalyticalRenderError(
                        "FluidSynth produced no audio file"
                    )

            except subprocess.TimeoutExpired as exc:
                raise AnalyticalRenderError(
                    "FluidSynth rendering timed out"
                ) from exc

            except OSError as exc:
                raise AnalyticalRenderError(
                    f"Cannot execute FluidSynth: {exc}"
                ) from exc

            finally:
                rendering_seconds = (
                    perf_counter() - render_started
                )

                diagnostic.unlink(missing_ok=True)

        cached = self.cache.get_or_render(
            identity,
            render,
        )

        return AnalyticalRealization(
            identity,
            cached,
            identification_seconds,
            rendering_seconds,
            perf_counter()-started,
        )
