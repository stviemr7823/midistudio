"""Render Queue, Audio, Effects (FluidSynth), and Synth configuration tabs."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from midi_studio.models import ChorusConfig, RenderOptions, ReverbConfig, SynthConfig
from midi_studio.platform_env import default_soundfont
from midi_studio.render.batch_runner import FILE_TYPES, INTERP, MP3_QUALITY, SAMPLE_FORMATS
from midi_studio.ui.widgets import CHORUS_PRESETS, REVERB_PRESETS, FileList, PresetBar, ispin, spin
from pathlib import Path
from midi_studio.ui.playback_soundfont import PlaybackSoundFontBar


class RenderTabsController(QObject):
    """Owns the four FluidSynth/batch-render tabs and their QSettings persistence."""

    soundfonts_changed = Signal(list)
    soundfont_library_changed = Signal()
    playback_soundfont_changed = Signal(list)
    synth_config_changed = Signal()
    add_active_midi_requested = Signal()

    def __init__(self, settings: QSettings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.soundfont_library: list[str] = []
        self.playback_soundfont: str = ""

        self.audio_tab = self._build_audio_tab()
        self.files_tab = self._build_files_tab()
        self.effects_tab = self._build_effects_tab()
        self.synth_tab = self._build_synth_tab()

        self.sf_list.items_changed.connect(
            self._on_render_soundfonts_changed
        )

    # ── Tab builders ──────────────────────────────────────────────────────────

    def _build_files_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        self.sf_list = FileList(
            "SoundFonts (later ones override earlier ones)",
            "SoundFonts (*.sf2 *.sf3 *.dls);;All files (*)",
            reorder=True,
        )
        self.midi_list = FileList(
            "Batch Render Queue (MIDI files)",
            "MIDI (*.mid *.midi *.kar);;All files (*)",
        )

        self.add_active_btn = QPushButton("Add Active MIDI to Render Queue")
        self.add_active_btn.setEnabled(False)
        self.add_active_btn.clicked.connect(self.add_active_midi_requested.emit)

        out = QGroupBox("Output")
        form = QFormLayout(out)
        self.out_dir = QLineEdit()
        self.out_dir.setPlaceholderText("(same folder as each MIDI file)")
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._pick_outdir)
        row = QHBoxLayout()
        row.addWidget(self.out_dir)
        row.addWidget(browse)
        form.addRow("Folder:", row)

        self.suffix = QLineEdit()
        self.suffix.setPlaceholderText("optional, e.g. _gm")
        form.addRow("Name suffix:", self.suffix)
        form.addRow("File type:", self.ftype)
        form.addRow("Sample format:", self.sfmt)
        form.addRow("Byte order:", self.endian)
        form.addRow("MP3 quality:", self.mp3q)
        hint = QLabel("MP3 renders a temporary WAV and encodes with ffmpeg (or lame). "
                      "Sample format and byte order are ignored for MP3.")
        hint.setWordWrap(True)
        form.addRow(hint)

        self.render_soundfont_bar = PlaybackSoundFontBar(self, rendering=True)
        lay.addWidget(self.render_soundfont_bar, 0)
        self.layers_toggle = QCheckBox("Advanced SoundFont layers")
        self.layers_toggle.toggled.connect(self.sf_list.setVisible)
        lay.addWidget(self.layers_toggle)
        self.sf_list.hide()
        lay.addWidget(self.sf_list, 1)
        lay.addWidget(self.midi_list, 1)
        lay.addWidget(self.add_active_btn)
        lay.addWidget(out)
        return w

    def _build_audio_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)

        self.rate = QComboBox()
        self.rate.setEditable(True)
        self.rate.addItems(["22050", "32000", "44100", "48000", "88200", "96000", "192000"])
        self.rate.setCurrentText("44100")

        self.ftype = QComboBox()
        self.ftype.addItems(list(FILE_TYPES) + ["mp3"])
        self.sfmt = QComboBox()
        self.sfmt.addItems(SAMPLE_FORMATS)
        self.endian = QComboBox()
        self.endian.addItems(["auto", "little", "big"])
        self.mp3q = QComboBox()
        self.mp3q.addItems(list(MP3_QUALITY))
        self.mp3q.setCurrentText("VBR V2 (~190 kbps)")
        self.ftype.currentTextChanged.connect(self.update_mp3_ui)

        self.gain = spin(0.0, 10.0, 0.2, 0.05)
        self.gain.valueChanged.connect(lambda _val: self.synth_config_changed.emit())

        form.addRow("Sample rate (Hz):", self.rate)
        form.addRow("Gain:", self.gain)
        form.addRow(
            QLabel(
                "FluidSynth's default gain is 0.2. Raise if renders are quiet; "
                "lower if dense passages clip."
            )
        )
        return w

    def _build_effects_tab(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)

        self.reverb_on = QGroupBox("Reverb")
        self.reverb_on.setCheckable(True)
        self.reverb_on.setChecked(True)
        rf = QFormLayout(self.reverb_on)
        self.rv_room = spin(0.0, 1.2, 0.2, 0.05)
        self.rv_damp = spin(0.0, 1.0, 0.0, 0.05)
        self.rv_width = spin(0.0, 100.0, 0.5, 0.5)
        self.rv_level = spin(0.0, 1.0, 0.9, 0.05)
        rf.addRow("Room size:", self.rv_room)
        rf.addRow("Damping:", self.rv_damp)
        rf.addRow("Width:", self.rv_width)
        rf.addRow("Level:", self.rv_level)
        self.rv_preset = PresetBar(
            "reverb",
            REVERB_PRESETS,
            [self.rv_room, self.rv_damp, self.rv_width, self.rv_level],
            self.settings,
        )
        rf.addRow(self.rv_preset)

        self.chorus_on = QGroupBox("Chorus")
        self.chorus_on.setCheckable(True)
        self.chorus_on.setChecked(True)
        cf = QFormLayout(self.chorus_on)
        self.ch_nr = ispin(0, 99, 3)
        self.ch_level = spin(0.0, 10.0, 2.0, 0.1)
        self.ch_speed = spin(0.1, 5.0, 0.3, 0.1)
        self.ch_depth = spin(0.0, 256.0, 8.0, 0.5)
        cf.addRow("Voices:", self.ch_nr)
        cf.addRow("Level:", self.ch_level)
        cf.addRow("Speed (Hz):", self.ch_speed)
        cf.addRow("Depth (ms):", self.ch_depth)
        self.ch_preset = PresetBar(
            "chorus",
            CHORUS_PRESETS,
            [self.ch_nr, self.ch_level, self.ch_speed, self.ch_depth],
            self.settings,
        )
        cf.addRow(self.ch_preset)

        self.reverb_on.toggled.connect(lambda _checked: self.synth_config_changed.emit())
        self.chorus_on.toggled.connect(lambda _checked: self.synth_config_changed.emit())
        for widget in (
                self.rv_room, self.rv_damp, self.rv_width, self.rv_level,
                self.ch_nr, self.ch_level, self.ch_speed, self.ch_depth,
        ):
            widget.valueChanged.connect(lambda _val: self.synth_config_changed.emit())

        lay.addWidget(self.reverb_on, 1)
        lay.addWidget(self.chorus_on, 1)
        return w

    def _build_synth_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)

        self.poly = ispin(1, 65535, 256)
        self.interp = QComboBox()
        self.interp.addItems(list(INTERP))
        self.bank = QComboBox()
        self.bank.addItems(["gm", "gs", "xg", "mma"])
        self.minnote = ispin(0, 5000, 10)
        self.channels = ispin(16, 256, 16)
        self.dynload = QCheckBox("Load samples on demand (saves RAM with big SoundFonts)")
        self.verbose = QCheckBox("Verbose output (-v)")
        self.extra = QLineEdit()
        self.extra.setPlaceholderText("e.g. -o synth.cpu-cores=4")

        form.addRow("Polyphony:", self.poly)
        form.addRow("Interpolation:", self.interp)
        form.addRow("Bank select mode:", self.bank)
        form.addRow("Min note length (ms):", self.minnote)
        form.addRow("MIDI channels:", self.channels)
        form.addRow(self.dynload)
        form.addRow(self.verbose)
        form.addRow("Extra arguments:", self.extra)
        return w

    # ── Helpers & config export ───────────────────────────────────────────────

    def _pick_outdir(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self.files_tab, "Output folder", self.out_dir.text()
        )
        if directory:
            self.out_dir.setText(directory)

    def update_mp3_ui(self) -> None:
        is_mp3 = self.ftype.currentText() == "mp3"
        self.mp3q.setEnabled(is_mp3)
        self.sfmt.setEnabled(not is_mp3)
        self.endian.setEnabled(not is_mp3)

    def _on_render_soundfonts_changed(self) -> None:
        paths = self.sf_list.items()
        self.soundfont_library = list(dict.fromkeys(
            self.soundfont_library + paths
        ))
        self.soundfonts_changed.emit(paths)

    def set_render_soundfont(self, path: str) -> None:
        path = str(path)
        if path and not Path(path).is_file():
            raise ValueError(f"SoundFont not found: {path}")
        paths = [path] if path else []
        if paths != self.sf_list.items():
            self.sf_list.set_items(paths)

    def playback_soundfont_paths(self) -> list[str]:
        return (
            [self.playback_soundfont]
            if self.playback_soundfont else []
        )

    def set_playback_soundfont(self, path: str) -> None:
        path = str(path)
        if path and not Path(path).is_file():
            raise ValueError(f"SoundFont not found: {path}")

        if path and path not in self.soundfont_library:
            self.soundfont_library.append(path)

        if path == self.playback_soundfont:
            return

        self.playback_soundfont = path
        self.playback_soundfont_changed.emit(
            self.playback_soundfont_paths()
        )

    def to_playback_config(self) -> SynthConfig:
        return replace(
            self.to_synth_config(),
            soundfonts=self.playback_soundfont_paths(),
        )

    def to_synth_config(self) -> SynthConfig:
        try:
            rate = int(self.rate.currentText().strip())
        except ValueError:
            rate = 44100
        return SynthConfig(
            soundfonts=self.sf_list.items(),
            sample_rate=rate,
            gain=self.gain.value(),
            polyphony=self.poly.value(),
            bank_mode=self.bank.currentText(),
            min_note_length_ms=self.minnote.value(),
            midi_channels=self.channels.value(),
            dynamic_sample_loading=self.dynload.isChecked(),
            reverb=ReverbConfig(
                enabled=self.reverb_on.isChecked(),
                room_size=self.rv_room.value(),
                damping=self.rv_damp.value(),
                width=self.rv_width.value(),
                level=self.rv_level.value(),
            ),
            chorus=ChorusConfig(
                enabled=self.chorus_on.isChecked(),
                voices=self.ch_nr.value(),
                level=self.ch_level.value(),
                speed_hz=self.ch_speed.value(),
                depth_ms=self.ch_depth.value(),
            ),
        )

    def to_render_options(self) -> RenderOptions:
        return RenderOptions(
            out_dir=self.out_dir.text().strip(),
            suffix=self.suffix.text().strip(),
            file_type=self.ftype.currentText(),
            sample_format=self.sfmt.currentText(),
            endian=self.endian.currentText(),
            mp3_quality_label=self.mp3q.currentText(),
            interp_label=self.interp.currentText(),
            verbose=self.verbose.isChecked(),
            extra_args=self.extra.text().strip(),
        )

    def _persisted_widgets(self) -> dict[str, QWidget]:
        return {
            "rate": self.rate,
            "ftype": self.ftype,
            "mp3q": self.mp3q,
            "sfmt": self.sfmt,
            "endian": self.endian,
            "gain": self.gain,
            "rv_room": self.rv_room,
            "rv_damp": self.rv_damp,
            "rv_width": self.rv_width,
            "rv_level": self.rv_level,
            "ch_nr": self.ch_nr,
            "ch_level": self.ch_level,
            "ch_speed": self.ch_speed,
            "ch_depth": self.ch_depth,
            "poly": self.poly,
            "interp": self.interp,
            "bank": self.bank,
            "minnote": self.minnote,
            "channels": self.channels,
            "dynload": self.dynload,
            "verbose": self.verbose,
            "extra": self.extra,
            "out_dir": self.out_dir,
            "suffix": self.suffix,
            "reverb_on": self.reverb_on,
            "chorus_on": self.chorus_on,
        }

    def load_settings(self) -> None:
        s = self.settings
        for name, w in self._persisted_widgets().items():
            val = s.value(name)
            if val is None:
                continue
            if isinstance(w, (QCheckBox, QGroupBox)):
                w.setChecked(str(val).lower() == "true")
            elif isinstance(w, QComboBox):
                w.setCurrentText(str(val))
            elif isinstance(w, QLineEdit):
                w.setText(str(val))
            elif isinstance(w, QDoubleSpinBox):
                w.setValue(float(val))
            else:
                w.setValue(int(val))

        legacy = s.value("soundfonts", [], type=list)
        migrated = s.contains("playback/soundfont")

        if migrated:
            sfs = s.value("render/soundfonts", [], type=list)
            library = s.value("soundfonts/library", [], type=list)
            selected = s.value("playback/soundfont", "", type=str)
        else:
            sfs = [p for p in legacy if Path(p).is_file()]
            if not sfs:
                fallback = default_soundfont()
                if fallback:
                    sfs = [str(fallback)]
            library = list(legacy) + sfs
            selected = sfs[-1] if sfs else ""

        self.soundfont_library = list(dict.fromkeys(
            library + sfs + ([selected] if selected else [])
        ))
        self.playback_soundfont = selected
        self.sf_list.set_items(sfs)

        if not migrated:
            self._save_soundfont_settings()
        self.update_mp3_ui()
        self.rv_preset.restore()  # new
        self.ch_preset.restore()

    def save_settings(self) -> None:
        s = self.settings
        for name, w in self._persisted_widgets().items():
            if isinstance(w, (QCheckBox, QGroupBox)):
                s.setValue(name, w.isChecked())
            elif isinstance(w, QComboBox):
                s.setValue(name, w.currentText())
            elif isinstance(w, QLineEdit):
                s.setValue(name, w.text())
            else:
                s.setValue(name, w.value())
        self._save_soundfont_settings()

    def _save_soundfont_settings(self) -> None:
        self.settings.setValue(
            "soundfonts/library", self.soundfont_library
        )
        self.settings.setValue(
            "playback/soundfont", self.playback_soundfont
        )
        self.settings.setValue(
            "render/soundfonts", self.sf_list.items()
        )