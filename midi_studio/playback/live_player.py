"""Real-time FluidSynth playback engine using libfluidsynth via ctypes."""

from __future__ import annotations

import ctypes
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal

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

        self._loaded_sfs: list[str] = []
        self._allocated_polyphony = 0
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
        lib.new_fluid_settings.restype = vp
        lib.delete_fluid_settings.argtypes = [vp]
        lib.fluid_settings_setstr.argtypes = [vp, cp, cp]
        lib.fluid_settings_setnum.argtypes = [vp, cp, cd]
        lib.fluid_settings_setint.argtypes = [vp, cp, ci]

        # Synth
        lib.new_fluid_synth.argtypes = [vp]
        lib.new_fluid_synth.restype = vp
        lib.delete_fluid_synth.argtypes = [vp]
        lib.fluid_synth_sfload.argtypes = [vp, cp, ci]
        lib.fluid_synth_sfload.restype = ci
        lib.fluid_synth_set_gain.argtypes = [vp, ctypes.c_float]
        lib.fluid_synth_all_notes_off.argtypes = [vp, ci]
        lib.fluid_synth_all_sounds_off.argtypes = [vp, ci]
        lib.fluid_synth_handle_midi_event.argtypes = [vp, vp]
        lib.fluid_synth_handle_midi_event.restype = ci

        # Reverb / Chorus (FluidSynth 2.x API)
        for fn, args in (
            ("fluid_synth_set_reverb_on", [vp, ci]),
            ("fluid_synth_set_reverb", [vp, cd, cd, cd, cd]),
            ("fluid_synth_set_chorus_on", [vp, ci]),
            ("fluid_synth_set_chorus", [vp, ci, cd, cd, cd, ci]),
        ):
            if hasattr(lib, fn):
                getattr(lib, fn).argtypes = args

        # Audio driver
        lib.new_fluid_audio_driver.argtypes = [vp, vp]
        lib.new_fluid_audio_driver.restype = vp
        lib.delete_fluid_audio_driver.argtypes = [vp]

        # Player
        lib.new_fluid_player.argtypes = [vp]
        lib.new_fluid_player.restype = vp
        lib.delete_fluid_player.argtypes = [vp]
        lib.fluid_player_add.argtypes = [vp, cp]
        lib.fluid_player_add.restype = ci
        lib.fluid_player_play.argtypes = [vp]
        lib.fluid_player_stop.argtypes = [vp]
        lib.fluid_player_seek.argtypes = [vp, ci]
        lib.fluid_player_get_status.argtypes = [vp]
        lib.fluid_player_get_status.restype = ci
        lib.fluid_player_get_current_tick.argtypes = [vp]
        lib.fluid_player_get_current_tick.restype = ci
        lib.fluid_player_get_total_ticks.argtypes = [vp]
        lib.fluid_player_get_total_ticks.restype = ci

        if hasattr(lib, "fluid_player_set_playback_callback"):
            lib.fluid_player_set_playback_callback.argtypes = [vp, _PLAYBACK_CB_TYPE, vp]
            lib.fluid_midi_event_get_type.argtypes = [vp]
            lib.fluid_midi_event_get_type.restype = ci
            lib.fluid_midi_event_get_channel.argtypes = [vp]
            lib.fluid_midi_event_get_channel.restype = ci

        self._lib = lib

    # ── Synth lifecycle ───────────────────────────────────────────────────────

    def _ensure_synth(self, config: SynthConfig) -> bool:
        if self._lib is None:
            self.status_message.emit("libfluidsynth not found — live playback unavailable.")
            return False

        if (self._synth is not None and self._loaded_sfs == config.soundfonts
                and self._allocated_polyphony >= config.polyphony):
            self.apply_synth_config(config)
            return True

        self._teardown_all()
        lib = self._lib

        settings = lib.new_fluid_settings()
        driver_name = default_audio_driver()
        if driver_name:
            lib.fluid_settings_setstr(settings, b"audio.driver", driver_name.encode())
        lib.fluid_settings_setnum(settings, b"synth.sample-rate", float(config.sample_rate))
        lib.fluid_settings_setint(settings, b"synth.polyphony", int(config.polyphony))
        lib.fluid_settings_setstr(settings, b"synth.midi-bank-select", config.bank_mode.encode())
        lib.fluid_settings_setint(settings, b"audio.period-size", 512)
        lib.fluid_settings_setint(settings, b"audio.periods", 4)

        synth = lib.new_fluid_synth(settings)
        loaded: list[str] = []
        for sf_path in config.soundfonts:
            if Path(sf_path).is_file():
                sf_id = lib.fluid_synth_sfload(synth, sf_path.encode("utf-8"), 1)
                if sf_id >= 0:
                    loaded.append(sf_path)

        if not loaded:
            lib.delete_fluid_synth(synth)
            lib.delete_fluid_settings(settings)
            self.status_message.emit("No valid SoundFonts loaded for live playback.")
            return False

        driver = lib.new_fluid_audio_driver(settings, synth)
        if not driver:
            lib.delete_fluid_synth(synth)
            lib.delete_fluid_settings(settings)
            self.status_message.emit("Failed to open FluidSynth audio driver.")
            return False

        self._settings = settings
        self._synth = synth
        self._driver = driver
        self._loaded_sfs = list(config.soundfonts)
        self._allocated_polyphony = config.polyphony
        self.apply_synth_config(config)
        return True

    def apply_synth_config(self, config: SynthConfig) -> None:
        if self._lib is None or self._synth is None:
            return
        lib = self._lib
        synth = self._synth
        lib.fluid_synth_set_gain(synth, ctypes.c_float(config.gain))

        if hasattr(lib, "fluid_synth_set_reverb_on"):
            lib.fluid_synth_set_reverb_on(synth, 1 if config.reverb.enabled else 0)
        if hasattr(lib, "fluid_synth_set_reverb"):
            lib.fluid_synth_set_reverb(
                synth,
                config.reverb.room_size,
                config.reverb.damping,
                config.reverb.width,
                config.reverb.level,
            )

        if hasattr(lib, "fluid_synth_set_chorus_on"):
            lib.fluid_synth_set_chorus_on(synth, 1 if config.chorus.enabled else 0)
        if hasattr(lib, "fluid_synth_set_chorus"):
            lib.fluid_synth_set_chorus(
                synth,
                config.chorus.voices,
                config.chorus.level,
                config.chorus.speed_hz,
                config.chorus.depth_ms,
                0,  # FLUID_CHORUS_MOD_SINE
            )

    # ── Playback controls ─────────────────────────────────────────────────────

    def load_midi(self, midi_path: Path, config: SynthConfig) -> bool:
        if not self._ensure_synth(config):
            return False

        self.stop()
        self._midi_path = midi_path
        self._retained_tick = 0
        return self._create_player(midi_path)

    def _create_player(self, midi_path: Path) -> bool:
        assert self._lib is not None and self._synth is not None
        lib = self._lib
        if self._player is not None:
            lib.fluid_player_stop(self._player)
            lib.delete_fluid_player(self._player)
            self._player = None

        player = lib.new_fluid_player(self._synth)
        if hasattr(lib, "fluid_player_set_playback_callback"):
            lib.fluid_player_set_playback_callback(player, self._cb_ref, self._synth)

        if lib.fluid_player_add(player, str(midi_path).encode("utf-8")) != 0:
            lib.delete_fluid_player(player)
            self.status_message.emit(f"fluid_player could not load {midi_path.name}")
            return False

        self._player = player
        self._is_playing = False
        self._is_paused = False
        return True

    def play(self) -> None:
        if self._lib is None or self._midi_path is None:
            return
        if self._is_playing:
            return

        target = getattr(self, "_retained_tick", 0)

        # Recreate the native player so that a previous
        # stop or seek cannot discard the intended position.
        if not self._create_player(self._midi_path):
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

    def _playback_callback(self, data: ctypes.c_void_p, event: ctypes.c_void_p) -> int:
        assert self._lib is not None
        ev_type = self._lib.fluid_midi_event_get_type(event)
        if ev_type == _MIDI_NOTE_ON:
            ch = self._lib.fluid_midi_event_get_channel(event)
            if self._channel_is_silenced(ch):
                return 0  # drop note_on for muted channel
        return int(self._lib.fluid_synth_handle_midi_event(data, event))

    def _silence_all_channels(self) -> None:
        if self._lib is None or self._synth is None:
            return
        for ch in range(16):
            self._lib.fluid_synth_all_notes_off(self._synth, ch)
            self._lib.fluid_synth_all_sounds_off(self._synth, ch)

    # ── Shutdown ──────────────────────────────────────────────────────────────

    def _teardown_all(self) -> None:
        if self._lib is None:
            return
        lib = self._lib
        if self._player is not None:
            lib.fluid_player_stop(self._player)
            lib.delete_fluid_player(self._player)
            self._player = None
        if self._driver is not None:
            lib.delete_fluid_audio_driver(self._driver)
            self._driver = None
        if self._synth is not None:
            lib.delete_fluid_synth(self._synth)
            self._synth = None
        if self._settings is not None:
            lib.delete_fluid_settings(self._settings)
            self._settings = None
        self._loaded_sfs = []
        self._allocated_polyphony = 0
        self._is_playing = False
        self._is_paused = False

    def shutdown(self) -> None:
        self._teardown_all()