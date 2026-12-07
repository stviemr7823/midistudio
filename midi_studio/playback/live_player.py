"""Real-time FluidSynth playback engine using libfluidsynth via ctypes."""

from __future__ import annotations

import ctypes
from pathlib import Path
from typing import Optional
from types import SimpleNamespace
from midi_studio.playback.ladspa_config import EffectsConfig
from midi_studio.playback.fluid_ladspa import Host, discover

from PySide6.QtCore import QObject, Signal

from midi_studio.audio.patch_assignments import PatchAssignments
from midi_studio.models import SynthConfig
from midi_studio.platform_env import default_audio_driver, find_libfluidsynth

# FluidSynth player status constants
FLUID_PLAYER_READY = 0
FLUID_PLAYER_PLAYING = 1
FLUID_PLAYER_STOPPING = 2
FLUID_PLAYER_DONE = 3

_MIDI_NOTE_ON = 0x90

_PLAYBACK_CB_TYPE = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


class LiveFluidPlayer(QObject):
    """Wraps libfluidsynth + fluid_player for real-time MIDI playback."""

    playback_finished = Signal()
    status_message = Signal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._lib: Optional[ctypes.CDLL] = None
        self._settings: Optional[ctypes.c_void_p] = None
        self._synth: Optional[ctypes.c_void_p] = None
        self._driver: Optional[ctypes.c_void_p] = None
        self._player: Optional[ctypes.c_void_p] = None

        self._patch_assignments = PatchAssignments()
        self._resolved_patches: dict[int, tuple[int, int, int]] = {}
        self._patch_error: str | None = None
        self._loaded_sfs: list[str] = []
        self._loaded_sf_ids: list[int] = []
        self._synth_identity: Optional[tuple] = None
        self._allocated_polyphony = 0
        self._ladspa_configuration = EffectsConfig()
        self._midi_path: Optional[Path] = None
        self._is_playing: bool = False
        self._is_paused: bool = False
        self._muted: list[bool] = [False] * 16
        self._solo: list[bool] = [False] * 16

        # Keep callback reference alive for the lifetime of the player
        self._cb_ref = _PLAYBACK_CB_TYPE(self._playback_callback)

        self._init_library()

    # ── Library & C-API bindings ──────────────────────────────────────────────

    @property
    def available(self) -> bool:
        return self._lib is not None

    @property
    def is_playing(self) -> bool:
        return self._is_playing

    @property
    def is_paused(self) -> bool:
        return self._is_paused

    def _init_library(self) -> None:
        lib_path = find_libfluidsynth()
        if not lib_path:
            return
        try:
            lib = ctypes.CDLL(lib_path)
        except OSError:
            return

        vp = ctypes.c_void_p
        ci = ctypes.c_int
        cd = ctypes.c_double
        cp = ctypes.c_char_p

        # Settings
        lib.new_fluid_settings.argtypes = []
        lib.new_fluid_settings.restype = vp
        lib.delete_fluid_settings.argtypes = [vp]
        lib.delete_fluid_settings.restype = None
        lib.fluid_settings_setstr.argtypes = [vp, cp, cp]
        lib.fluid_settings_setstr.restype = ci
        lib.fluid_settings_setnum.argtypes = [vp, cp, cd]
        lib.fluid_settings_setnum.restype = ci
        lib.fluid_settings_setint.argtypes = [vp, cp, ci]
        lib.fluid_settings_setint.restype = ci

        # Synth
        lib.new_fluid_synth.argtypes = [vp]
        lib.new_fluid_synth.restype = vp
        lib.delete_fluid_synth.argtypes = [vp]
        lib.delete_fluid_synth.restype = None
        lib.fluid_synth_system_reset.argtypes = [vp]
        lib.fluid_synth_system_reset.restype = ci
        lib.fluid_synth_sfload.argtypes = [vp, cp, ci]
        lib.fluid_synth_sfload.restype = ci
        lib.fluid_synth_program_select.argtypes = [vp, ci, ci, ci, ci]
        lib.fluid_synth_program_select.restype = ci
        lib.fluid_synth_set_gain.argtypes = [vp, ctypes.c_float]
        lib.fluid_synth_set_gain.restype = None
        lib.fluid_synth_all_notes_off.argtypes = [vp, ci]
        lib.fluid_synth_all_sounds_off.argtypes = [vp, ci]
        lib.fluid_synth_handle_midi_event.argtypes = [vp, vp]
        lib.fluid_synth_handle_midi_event.restype = ci

        from midi_studio.playback.fluid_effects import bind_effects
        bind_effects(lib)

        # Audio driver
        lib.new_fluid_audio_driver.argtypes = [vp, vp]
        lib.new_fluid_audio_driver.restype = vp
        lib.delete_fluid_audio_driver.argtypes = [vp]
        lib.delete_fluid_audio_driver.restype = None

        # Player
        lib.new_fluid_player.argtypes = [vp]
        lib.new_fluid_player.restype = vp
        lib.delete_fluid_player.argtypes = [vp]
        lib.delete_fluid_player.restype = None
        lib.fluid_player_add.argtypes = [vp, cp]
        lib.fluid_player_add.restype = ci
        lib.fluid_player_play.argtypes = [vp]
        lib.fluid_player_stop.argtypes = [vp]
        lib.fluid_player_stop.restype = ci
        lib.fluid_player_join.argtypes = [vp]
        lib.fluid_player_join.restype = ci
        lib.fluid_player_seek.argtypes = [vp, ci]
        lib.fluid_player_get_status.argtypes = [vp]
        lib.fluid_player_get_status.restype = ci
        lib.fluid_player_get_current_tick.argtypes = [vp]
        lib.fluid_player_get_current_tick.restype = ci
        lib.fluid_player_get_total_ticks.argtypes = [vp]
        lib.fluid_player_get_total_ticks.restype = ci

        if hasattr(lib, "fluid_player_set_playback_callback"):
            lib.fluid_player_set_playback_callback.argtypes = [vp, _PLAYBACK_CB_TYPE, vp]
            lib.fluid_player_set_playback_callback.restype = ci
            lib.fluid_midi_event_get_type.argtypes = [vp]
            lib.fluid_midi_event_get_type.restype = ci
            lib.fluid_midi_event_get_channel.argtypes = [vp]
            lib.fluid_midi_event_get_channel.restype = ci
            lib.fluid_midi_event_get_control.argtypes = [vp]
            lib.fluid_midi_event_get_control.restype = ci

        for name, result in (
            ("fluid_synth_get_cpu_load", ctypes.c_double),
            ("fluid_synth_get_active_voice_count", ctypes.c_int),
            ("fluid_synth_get_polyphony", ctypes.c_int),
            ("fluid_synth_get_gain", ctypes.c_float),
        ):
            fn = getattr(lib, name, None)
            if fn is not None:
                fn.argtypes = [vp]
                fn.restype = result
        self._lib = lib

    # ── Synth lifecycle ───────────────────────────────────────────────────────

    def diagnostics_snapshot(self) -> dict:
        """Read on the QObject owner thread only; no native ownership changes."""
        from PySide6.QtCore import QThread
        if QThread.currentThread() != self.thread():
            raise RuntimeError("Diagnostics must run on playback owner thread")
        result = {"active": bool(self._synth), "driver_active": bool(self._driver),
                  "soundfonts": (), "sample_rate": None, "driver": None,
                  "cpu_load": None, "voices": None, "polyphony": None, "gain": None}
        if self._lib is None or not self._synth:
            return result
        if self._synth_identity:
            result["sample_rate"] = self._synth_identity[1]
            result["driver"] = self._synth_identity[3]
        result["soundfonts"] = tuple(zip(self._loaded_sfs, self._loaded_sf_ids))
        for key, suffix in (("cpu_load", "cpu_load"), ("voices", "active_voice_count"),
                            ("polyphony", "polyphony"), ("gain", "gain")):
            fn = getattr(self._lib, "fluid_synth_get_" + suffix, None)
            if fn is not None:
                result[key] = fn(self._synth)
        return result

    def _ensure_synth(self, config: SynthConfig, effects: EffectsConfig | None = None) -> bool:
        if self._lib is None:
            self.status_message.emit("libfluidsynth not found — live playback unavailable.")
            return False

        lib = self._lib
        try:
            effects = effects if effects is not None else EffectsConfig()
            if not isinstance(effects, EffectsConfig):
                raise ValueError("Invalid acoustic configuration")
            enabled = bool(effects.chain or effects.reverb)
            paths = {}
            if enabled:
                effects.resolved(config.sample_rate)
                paths = discover()
                for key in (*effects.chain, effects.reverb):
                    if key and not paths.get(key):
                        raise RuntimeError(f"Audio Effects plugin missing: {key}")
            driver_name = default_audio_driver()
            identity = (tuple(config.soundfonts), float(config.sample_rate),
                        config.bank_mode, driver_name, 512, 4, effects if enabled else None)
            if (self._synth is not None and self._synth_identity == identity
                    and self._allocated_polyphony >= config.polyphony):
                self.apply_synth_config(config, strict=True) if enabled else self.apply_synth_config(config)
                return True
            self._teardown_all()
        except Exception as exc:
            self.status_message.emit(str(exc))
            return False

        try:
            settings = lib.new_fluid_settings()
            if not settings:
                raise RuntimeError(
                    "FluidSynth settings allocation failed."
                )
            self._settings = settings

            def setting(fn, name, value):
                if fn(settings, name, value) != 0:
                    raise RuntimeError(f"FluidSynth rejected setting {name.decode()}")

            if driver_name:
                setting(lib.fluid_settings_setstr, b"audio.driver", driver_name.encode())
            setting(lib.fluid_settings_setnum, b"synth.sample-rate", float(config.sample_rate))
            setting(lib.fluid_settings_setint, b"synth.polyphony", int(config.polyphony))
            setting(lib.fluid_settings_setstr, b"synth.midi-bank-select", config.bank_mode.encode())
            setting(lib.fluid_settings_setint, b"audio.period-size", 512)
            setting(lib.fluid_settings_setint, b"audio.periods", 4)

            if enabled:
                setting(lib.fluid_settings_setint, b"synth.ladspa.active", 1)
            synth = lib.new_fluid_synth(settings)
            if not synth:
                raise RuntimeError(
                    "FluidSynth synthesizer allocation failed."
                )
            self._synth = synth

            if not config.soundfonts:
                raise RuntimeError("No SoundFonts requested for live playback.")
            for sf_path in config.soundfonts:
                if not Path(sf_path).is_file():
                    raise RuntimeError(f"SoundFont not found: {sf_path}")
                sf_id = lib.fluid_synth_sfload(synth, str(sf_path).encode("utf-8"), 1)
                if sf_id < 0:
                    raise RuntimeError(f"SoundFont load failed: {sf_path}")
                self._loaded_sfs.append(sf_path)
                self._loaded_sf_ids.append(sf_id)

            self._ladspa_configuration = effects
            self._synth_identity = identity
            self._allocated_polyphony = config.polyphony
            self.apply_synth_config(config, strict=True) if enabled else self.apply_synth_config(config)
            if enabled:
                # Host is borrowed only for construction. Synth owns the graph.
                effects.apply(Host(lib, synth), config.sample_rate, paths)
                self.status_message.emit("Audio Effects active for live playback.")
                if any(k in effects.chain for k in ("fast", "tap_limiter")):
                    self.status_message.emit("Native effect returns may bypass LADSPA peak protection.")
            return True

        except Exception as exc:
            self._teardown_all()
            self.status_message.emit(str(exc))
            return False

    def apply_synth_config(self, config: SynthConfig, *, strict: bool = False) -> None:
        if self._lib is None or self._synth is None:
            return
        lib = self._lib
        synth = self._synth
        lib.fluid_synth_set_gain(synth, ctypes.c_float(config.gain))

        from midi_studio.playback.fluid_effects import apply_effects
        try:
            if self._ladspa_configuration.reverb:
                r = config.reverb
                # Do not mutate the UI's native reverb settings.
                config = SimpleNamespace(reverb=SimpleNamespace(
                    enabled=False, room_size=r.room_size, damping=r.damping,
                    width=r.width, level=r.level), chorus=config.chorus)
            apply_effects(lib, synth, config)
        except RuntimeError as exc:
            if strict:
                raise
            self.status_message.emit(str(exc))

    # ── Playback controls ─────────────────────────────────────────────────────

    def load_midi(self, midi_path: Path, config: SynthConfig,
                  effects: EffectsConfig | None = None, *,
                  assignments: PatchAssignments | None = None) -> bool:
        requested = assignments if assignments is not None else PatchAssignments()
        if not isinstance(requested, PatchAssignments):
            self.status_message.emit("Invalid patch assignments.")
            return False
        if self._is_playing and requested != self._patch_assignments:
            self.status_message.emit("Stop playback before changing patch assignments.")
            return False
        try:
            requested.resolve({p: 0 for p in config.soundfonts})
            if requested.entries and (self._lib is None or not hasattr(
                    self._lib, "fluid_player_set_playback_callback")):
                raise RuntimeError("Explicit patches require a MIDI playback callback.")
        except Exception as exc:
            self.status_message.emit(str(exc))
            return False
        if not self._ensure_synth(config, effects):
            self._midi_path = None
            return False

        self.stop()
        try:
            self._release_player_and_driver()
            self._resolved_patches = {
                ch: (sf, bank, program)
                for ch, sf, bank, program in requested.resolve(
                    dict(zip(self._loaded_sfs, self._loaded_sf_ids)))
            }
        except Exception as exc:
            self._midi_path = None
            self.status_message.emit(str(exc))
            return False
        self._patch_assignments = requested
        self._midi_path = midi_path
        self._retained_tick = 0
        ok = self._create_player(midi_path, reset_state=True)
        if not ok:
            self._midi_path = None
        return ok

    def _create_player(self, midi_path: Path, *, reset_state: bool = False) -> bool:
        assert self._lib is not None and self._synth is not None
        lib = self._lib
        try:
            self._release_player_and_driver()
        except Exception as exc:
            self.status_message.emit(str(exc))
            return False

        try:
            self._is_playing = False
            self._is_paused = False
            if reset_state and lib.fluid_synth_system_reset(self._synth) != 0:
                raise RuntimeError("FluidSynth musical state reset failed.")
            self._patch_error = None
            self._restore_patches(self._synth)
            player = lib.new_fluid_player(self._synth)
            if not player:
                raise RuntimeError(
                    "FluidSynth player allocation failed."
                )

            self._player = player

            if hasattr(lib, "fluid_player_set_playback_callback"):
                rc = lib.fluid_player_set_playback_callback(
                    player, self._cb_ref, self._synth
                )
                if rc != 0:
                    raise RuntimeError(
                        "FluidSynth playback callback setup failed."
                    )

            if lib.fluid_player_add(
                player, str(midi_path).encode("utf-8")
            ) != 0:
                raise RuntimeError(
                    f"fluid_player could not load {midi_path.name}"
                )

            driver = lib.new_fluid_audio_driver(self._settings, self._synth)
            if not driver:
                raise RuntimeError("Failed to restore FluidSynth audio driver.")
            self._driver = driver
            return True

        except Exception as exc:
            # Do not retry destruction after a failed synchronization.
            if self._driver is None:
                self._release_player_and_driver()
            self.status_message.emit(str(exc))
            return False

    def play(self) -> None:
        if self._lib is None or self._midi_path is None:
            return
        if self._is_playing:
            return

        target = getattr(self, "_retained_tick", 0)

        # Recreate the native player so that a previous
        # stop or seek cannot discard the intended position.
        if not self._create_player(self._midi_path, reset_state=(target == 0)):
            return

        assert self._player is not None

        if target:
            rc = self._lib.fluid_player_seek(
                self._player, target
            )
            if rc != 0:
                self.status_message.emit(
                    f"Playback seek failed at tick {target}"
                )
                return

        if self._lib.fluid_player_play(self._player) != 0:
            self.status_message.emit(
                "FluidSynth could not start playback"
            )
            return

        self._is_playing = True
        self._is_paused = False

    def pause(self) -> None:
        if self._lib is None or self._player is None or not self._is_playing:
            return

        self._retained_tick = max(
            0,
            int(self._lib.fluid_player_get_current_tick(
                self._player
            )),
        )

        self._lib.fluid_player_stop(self._player)
        self._silence_all_channels()
        self._is_playing = False
        self._is_paused = True

    def stop(self) -> None:
        self._retained_tick = 0

        if self._lib is None:
            return

        if self._player is not None:
            self._lib.fluid_player_stop(self._player)

        self._silence_all_channels()
        self._is_playing = False
        self._is_paused = False

    def seek(self, tick: int) -> None:
        target = max(0, int(tick))

        if not self._is_playing:
            self._retained_tick = target
            return

        if self._lib is None or self._player is None:
            return

        self._silence_all_channels()

        rc = self._lib.fluid_player_seek(
            self._player, target
        )

        if rc == 0:
            self._retained_tick = target
        else:
            self.status_message.emit(
                f"Playback seek failed at tick {target}"
            )

    def restore_paused_position(self, tick: int) -> bool:
        """Retain a paused position without starting playback.

        The revised MIDI must already be successfully
        loaded. The native player remains stopped.
        """

        if (
            self._is_playing
            or self._lib is None
            or self._player is None
            or self._midi_path is None
        ):
            return False

        self._retained_tick = max(0, int(tick))

        self._is_paused = True

        return True

    def current_tick(self) -> int:
        if not self._is_playing:
            return getattr(self, "_retained_tick", 0)

        if self._lib is None or self._player is None:
            return 0

        return int(
            self._lib.fluid_player_get_current_tick(
                self._player
            )
        )

    def poll_finished(self) -> bool:
        """Check if fluid_player reached the end of the sequence."""
        if not self._is_playing or self._lib is None or self._player is None:
            return False
        if self._patch_error is not None:
            message = self._patch_error
            self.stop()
            self.status_message.emit(message)
            self.playback_finished.emit()
            return True
        status = self._lib.fluid_player_get_status(self._player)
        if status == FLUID_PLAYER_DONE:
            self._is_playing = False
            self._is_paused = False
            self._retained_tick = 0
            self.playback_finished.emit()
            return True
        return False

    # ── Channel Mute / Solo ───────────────────────────────────────────────────

    def set_channel_mix(self, muted: list[bool], solo: list[bool]) -> None:
        self._muted = list(muted[:16])
        self._solo = list(solo[:16])
        if self._lib is not None and self._synth is not None:
            for ch in range(16):
                if self._channel_is_silenced(ch):
                    self._lib.fluid_synth_all_notes_off(self._synth, ch)

    def _channel_is_silenced(self, ch: int) -> bool:
        if not 0 <= ch < 16:
            return False
        if any(self._solo):
            return not self._solo[ch]
        return self._muted[ch]

    def _restore_patches(self, synth) -> None:
        for ch, patch in self._resolved_patches.items():
            if self._lib.fluid_synth_program_select(synth, ch, *patch) != 0:
                raise RuntimeError(f"Explicit patch selection failed on channel {ch + 1}.")

    def _playback_callback(self, data: ctypes.c_void_p, event: ctypes.c_void_p) -> int:
        assert self._lib is not None
        ev_type = self._lib.fluid_midi_event_get_type(event)
        if ev_type == _MIDI_NOTE_ON:
            ch = self._lib.fluid_midi_event_get_channel(event)
            if self._channel_is_silenced(ch):
                return 0  # drop note_on for muted channel
        if not self._resolved_patches:
            return int(self._lib.fluid_synth_handle_midi_event(data, event))
        if self._patch_error is not None:
            return -1
        try:
            if ev_type in (0xB0, 0xC0):
                ch = self._lib.fluid_midi_event_get_channel(event)
                if ch in self._resolved_patches:
                    if ev_type == 0xC0 or self._lib.fluid_midi_event_get_control(event) in (0, 32):
                        return 0
            rc = int(self._lib.fluid_synth_handle_midi_event(data, event))
            # SysEx may reset instrument state. Restore after forwarding it.
            if ev_type in (0xF0, 0xFF):
                self._restore_patches(data)
            return rc
        except Exception as exc:
            # Never propagate a Python exception across the native callback.
            self._patch_error = str(exc)
            return -1

    def _silence_all_channels(self) -> None:
        if self._lib is None or self._synth is None:
            return
        for ch in range(16):
            self._lib.fluid_synth_all_notes_off(self._synth, ch)
            self._lib.fluid_synth_all_sounds_off(self._synth, ch)

    # ── Shutdown ──────────────────────────────────────────────────────────────

    def _release_player_and_driver(self) -> None:
        """Quiesce native rendering before deleting its player."""
        if self._lib is None:
            return
        lib = self._lib
        if self._player is not None:
            if lib.fluid_player_stop(self._player) != 0:
                raise RuntimeError("FluidSynth player stop failed; resources retained.")
            if lib.fluid_player_join(self._player) != 0:
                raise RuntimeError("FluidSynth player join failed; resources retained.")
        if self._driver is not None:
            lib.delete_fluid_audio_driver(self._driver)
            self._driver = None
        if self._player is not None:
            lib.delete_fluid_player(self._player)
            self._player = None

    def _teardown_all(self) -> None:
        if self._lib is None:
            return
        lib = self._lib
        self._release_player_and_driver()
        if self._synth is not None:
            lib.delete_fluid_synth(self._synth)
            self._synth = None
        if self._settings is not None:
            lib.delete_fluid_settings(self._settings)
            self._settings = None
        self._loaded_sfs = []
        self._loaded_sf_ids = []
        self._resolved_patches = {}
        self._synth_identity = None
        self._allocated_polyphony = 0
        self._ladspa_configuration = EffectsConfig()
        self._is_playing = False
        self._is_paused = False

    def shutdown(self) -> None:
        self._teardown_all()