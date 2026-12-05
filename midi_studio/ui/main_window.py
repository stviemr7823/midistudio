"""Main 3-zone workbench window for MIDI Studio."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QSettings, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QCloseEvent, QDragEnterEvent, QDropEvent, QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from midi_studio.engine.midi_brief import to_brief
from midi_studio.engine.midi_reader import (
    analyze_midi,
    apply_soundfont_stack,
    seconds_to_tick,
    tick_to_seconds,
)
from midi_studio.engine.sf_inspect import load_soundfont_stack
from midi_studio.models import MidiDocument, SoundFontStack
from midi_studio.midi.working_copy import WorkingMidi
from midi_studio.midi.patch_edit import substitute_program
from midi_studio.audio.polyphony import capacity_config
from midi_studio.playback.live_player import LiveFluidPlayer
from midi_studio.platform_env import find_fluidsynth_cli, find_mp3_encoder, install_hint
from midi_studio.render.batch_runner import BatchRenderRunner
from midi_studio.ui.analysis_panel import AnalysisPanel, ScoreOverviewWidget
from midi_studio.ui.channel_panel import ChannelPanel
from midi_studio.ui.render_tabs import RenderTabsController
from midi_studio.ui.playback_soundfont import PlaybackSoundFontBar
from midi_studio.ui.viewport_3d import SequenceViewport3D
from midi_studio.ui.transport_bar import TransportBar
from midi_studio.engine.instrument_profiles import load_instrument_registry
from midi_studio.platform_env import user_profiles_path
from midi_studio.engine.playability import run_playability
from midi_studio.ui.problems_panel import ProblemsPanel
from midi_studio.engine.diagnostics import Diagnostic, coalesce_diagnostics
from midi_studio.ui.viewport_tabs import TabbedViewport3D
from midi_studio.ui.analysis_context import AnalysisContextDialog, prepare_analysis


ACTIVE_RENDER_ENTRY = "Active composition"


class _PreparationDialog(QDialog):
    """Modal status only; the worker owns the preparation lifetime."""
    def __init__(self, name, parent):
        super().__init__(parent)
        self.setWindowTitle("Opening composition")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(name))
        self.status = QLabel("Reading MIDI…")
        layout.addWidget(self.status)
        progress = QProgressBar()
        progress.setRange(0, 0)
        layout.addWidget(progress)
        self.setMinimumWidth(360)

    def reject(self):
        pass

    def closeEvent(self, event):
        event.ignore()


class _MidiLoadWorker(QObject):
    """Background worker so MIDI parsing never stalls the UI thread."""

    finished = Signal(object)  # MidiDocument
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, path: Path, sf_stack: Optional[SoundFontStack]) -> None:
        super().__init__()
        self._path = path
        self._sf_stack = sf_stack

    @Slot()
    def run(self) -> None:
        try:
            self.progress.emit("Reading MIDI and channel statistics…")
            doc = analyze_midi(self._path, sf_stack=self._sf_stack)
            self.progress.emit("Preparing deterministic musical analysis…")
            doc.prepared_analysis = prepare_analysis(self._path)
            self.progress.emit("Preparing visualizations and playback…")
            self.finished.emit(doc)
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MIDI Studio")
        self.resize(1240, 840)
        self.setAcceptDrops(True)

        self.settings = QSettings("midi_studio", "midi_studio")
        self.active_midi_path: Optional[Path] = None
        self.active_doc: Optional[MidiDocument] = None
        self._working_midi: Optional[WorkingMidi] = None
        self._pending_working_midi: Optional[WorkingMidi] = None
        self.sf_stack: SoundFontStack = SoundFontStack()
        self._load_thread: Optional[QThread] = None
        self._load_worker: Optional[_MidiLoadWorker] = None
        self._preparation_dialog = None

        self.live_player = LiveFluidPlayer(self)
        self.batch_runner = BatchRenderRunner(self)
        self.render_tabs = RenderTabsController(self.settings, self)

        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(16)  # ~60 Hz UI sync

        self._build_menus()
        self._build_layout()
        self._wire_signals()

        self.render_tabs.load_settings()
        self.transport.set_gain(self.render_tabs.gain.value())
        self._reload_soundfont_stack(self.render_tabs.playback_soundfont_paths())
        self._check_environment()
        self.instrument_registry = load_instrument_registry(user_path=user_profiles_path())
        self._acoustic_diagnostics: list[Diagnostic] = []
        QTimer.singleShot(0, self._restore_last_midi)

    # ── Menus ─────────────────────────────────────────────────────────────────

    def _build_menus(self) -> None:
        menu_bar = self.menuBar()

        file_menu = menu_bar.addMenu("&File")
        open_act = QAction("&Open MIDI...", self)
        open_act.setShortcut(QKeySequence.StandardKey.Open)
        open_act.triggered.connect(self.open_midi_dialog)
        file_menu.addAction(open_act)

        add_sf_act = QAction("Add &SoundFont...", self)
        add_sf_act.triggered.connect(self._manage_playback_soundfonts)
        file_menu.addAction(add_sf_act)

        self.export_brief_act = QAction("&Export Brief...", self)
        self.export_brief_act.setEnabled(False)
        self.export_brief_act.triggered.connect(self.export_brief_dialog)
        file_menu.addAction(self.export_brief_act)
        self.open_render_act = QAction("Render MIDI to Audio...", self)
        self.open_render_act.triggered.connect(self.show_render_dialog)
        file_menu.addAction(self.open_render_act)

        file_menu.addSeparator()
        quit_act = QAction("&Quit", self)
        quit_act.setShortcut(QKeySequence.StandardKey.Quit)
        quit_act.triggered.connect(self.close)
        file_menu.addAction(quit_act)

        view_menu = menu_bar.addMenu("&View")
        view_menu.addAction("Reset Layout (Phase 4)").setEnabled(False)

        playback_menu = menu_bar.addMenu("&Playback")
        self.play_pause_act = QAction("&Play / Pause", self)
        self.play_pause_act.setShortcut(QKeySequence(Qt.Key.Key_Space))
        self.play_pause_act.setEnabled(False)
        self.play_pause_act.triggered.connect(self._toggle_play_pause)
        playback_menu.addAction(self.play_pause_act)

        self.stop_act = QAction("&Stop", self)
        self.stop_act.setEnabled(False)
        self.stop_act.triggered.connect(self._stop_playback)
        playback_menu.addAction(self.stop_act)

        analysis_menu = menu_bar.addMenu("&Analysis")

        self.analyze_composition_act = QAction(
            "Analyze Composition...", self
        )

        self.analyze_composition_act.setEnabled(False)

        self.analyze_composition_act.triggered.connect(
            self.show_analysis_context
        )

        analysis_menu.addAction(
            self.analyze_composition_act
        )

        help_menu = menu_bar.addMenu("&Help")
        about_act = QAction("&About MIDI Studio", self)
        about_act.triggered.connect(self._show_about)
        help_menu.addAction(about_act)

    # ── 3-Zone Workbench Layout ───────────────────────────────────────────────

    def _build_layout(self) -> None:
        # Zone 1 (Top): 3D Viewport (left) + Score Overview / 16-Channel Mixer (right)
        top_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._instrument_splitter = top_splitter

        self.viewport = SequenceViewport3D()
        self.viewport_tabs = TabbedViewport3D(self.viewport)
        top_splitter.addWidget(self.viewport_tabs)

        right_panel = QWidget()
        right_panel.setMinimumWidth(260)
        right_lay = QVBoxLayout(right_panel)
        right_lay.setContentsMargins(6, 0, 0, 0)
        right_lay.setSpacing(6)

        self.channel_panel = ChannelPanel()

        right_lay.addWidget(QLabel("Instruments"))
        right_lay.addWidget(self.channel_panel, 1)

        top_splitter.addWidget(right_panel)
        top_splitter.setStretchFactor(0, 1)
        top_splitter.setStretchFactor(1, 0)
        top_splitter.setChildrenCollapsible(False)
        top_splitter.setSizes([900, 300])

        saved_splitter = self.settings.value(
            "layout/instrument_splitter"
        )
        if saved_splitter is not None:
            if not top_splitter.restoreState(saved_splitter):
                top_splitter.setSizes([900, 300])

        # Zone 2 (Middle): Transport Bar
        self.transport = TransportBar()
        self.open_render_btn = QPushButton("Render...")
        self.open_render_btn.clicked.connect(self.show_render_dialog)
        self.transport.layout().addWidget(self.open_render_btn)
        self.viewport_tabs.install_camera_control(
            self.transport.cam_combo
        )

        upper_container = QWidget()
        upper_lay = QVBoxLayout(upper_container)
        upper_lay.setContentsMargins(0, 0, 0, 0)
        upper_lay.addWidget(top_splitter, 1)
        upper_lay.addWidget(self.transport)

        # Zone 3 (Bottom): Workspace tabs
        bottom_panel = QWidget()
        bottom_lay = QVBoxLayout(bottom_panel)
        bottom_lay.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        self.analysis_panel = AnalysisPanel()
        self.playback_soundfont_bar = PlaybackSoundFontBar(self.render_tabs)
        overview_layout = self.analysis_panel.layout()
        overview_layout.insertWidget(0, self.playback_soundfont_bar, 0)
        overview_layout.setStretch(0, 0)
        overview_layout.setStretch(1, 1)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)

        self.problems_panel = ProblemsPanel()
        self.tabs.addTab(self.analysis_panel, "Overview")
        self.tabs.addTab(self.problems_panel, "Findings (0)")
        self.tabs.addTab(self.render_tabs.audio_tab, "Audio")
        self.tabs.addTab(self.render_tabs.effects_tab, "Effects")
        self.tabs.addTab(self.render_tabs.synth_tab, "Synth")
        self.tabs.addTab(self.log, "Log")

        self.render_btn = QPushButton("Render")
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.preview_btn = QPushButton("Show command")
        self.progress = QProgressBar()

        render_strip = QHBoxLayout()
        render_strip.addWidget(self.render_btn)
        render_strip.addWidget(self.cancel_btn)
        render_strip.addWidget(self.preview_btn)
        render_strip.addWidget(self.progress, 1)

        bottom_lay.addWidget(self.tabs, 1)
        self.render_tabs.files_tab.layout().addLayout(render_strip)

        self.render_dialog = QDialog(self)
        self.render_dialog.setWindowTitle("Render MIDI to Audio")
        self.render_dialog.setModal(False)
        self.render_dialog.resize(760, 680)
        dialog_layout = QVBoxLayout(self.render_dialog)
        dialog_layout.addWidget(self.render_tabs.files_tab, 1)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.render_dialog.close)
        dialog_layout.addWidget(close_button, 0, Qt.AlignmentFlag.AlignRight)

        main_splitter = QSplitter(Qt.Orientation.Vertical)
        self._workspace_splitter = main_splitter
        main_splitter.addWidget(upper_container)
        main_splitter.addWidget(bottom_panel)
        main_splitter.setStretchFactor(0, 3)
        main_splitter.setStretchFactor(1, 2)
        main_splitter.setChildrenCollapsible(False)
        main_splitter.setSizes([480, 320])

        saved_workspace = self.settings.value(
            "layout/workspace_splitter"
        )

        if saved_workspace is not None:
            from PySide6.QtCore import QByteArray

            if isinstance(saved_workspace, QByteArray):
                if not main_splitter.restoreState(saved_workspace):
                    main_splitter.setSizes([480, 320])

        central = QWidget()
        root_lay = QVBoxLayout(central)
        root_lay.addWidget(main_splitter)
        self.setCentralWidget(central)

    # ── Wiring ────────────────────────────────────────────────────────────────

    def _wire_signals(self) -> None:
        self.render_btn.clicked.connect(self._start_render)
        self.cancel_btn.clicked.connect(self.batch_runner.cancel)
        self.preview_btn.clicked.connect(self._show_command)
        self.render_tabs.add_active_midi_requested.connect(self._add_active_to_queue)
        self.render_tabs.playback_soundfont_changed.connect(self._reload_soundfont_stack)
        self.playback_soundfont_bar.retry_requested.connect(
            lambda: self._reload_soundfont_stack(self.render_tabs.playback_soundfont_paths())
        )
        self.render_tabs.synth_config_changed.connect(self._on_synth_config_changed)

        self.channel_panel.mix_state_changed.connect(self._on_mix_state_changed)
        self.channel_panel.patch_requested.connect(self._apply_patch)

        self.transport.play_pause_clicked.connect(self._toggle_play_pause)
        self.transport.stop_clicked.connect(self._stop_playback)
        self.transport.seek_requested.connect(self._seek_playback)
        self.transport.cam_combo.setEnabled(True)
        self.transport.camera_mode_changed.connect(self.viewport_tabs.set_camera_mode)

        self.live_player.playback_finished.connect(self._on_playback_finished)
        self.live_player.status_message.connect(self.log.appendPlainText)
        self._sync_timer.timeout.connect(self._sync_playback_ui)

        self.batch_runner.log_line.connect(self.log.appendPlainText)
        self.batch_runner.progress_changed.connect(self._on_progress)
        self.batch_runner.running_changed.connect(self._set_running)
        self.transport.gain_changed.connect(self._on_transport_gain_changed)
        self.problems_panel.diagnostic_selected.connect(self._on_diagnostic_selected)
        self.batch_runner.acoustic_ready.connect(self._on_acoustic_ready)

    def _check_environment(self) -> None:
        if not find_fluidsynth_cli():
            self.log.appendPlainText(
                f"fluidsynth not found on PATH. Install with: {install_hint('fluidsynth')}"
            )
        if not self.live_player.available:
            self.log.appendPlainText(
                "libfluidsynth not found — live playback will be disabled."
            )

    # ── SoundFont Stack ───────────────────────────────────────────────────────

    def _reload_soundfont_stack(self, sf_paths: list[str]) -> None:
        tick = 0
        if self.active_doc is not None:
            if self.play_pause_act.isEnabled():
                tick = self.live_player.current_tick()
            self._sync_timer.stop()
            self.live_player.stop()
        self.sf_stack = load_soundfont_stack(sf_paths)
        self.playback_soundfont_bar.refresh()
        self.log.appendPlainText(
            f"SoundFont stack loaded: {len(self.sf_stack.paths)} bank(s), "
            f"{len(self.sf_stack.presets)} preset(s)."
        )
        if self.active_doc is not None:
            ok = self._prepare_live_playback(self.active_doc)
            if not ok:
                self.sf_stack = SoundFontStack()
            apply_soundfont_stack(self.active_doc, self.sf_stack)
            self.active_doc.brief_text = to_brief(self.active_doc)
            self.channel_panel.set_document(self.active_doc)
            self.analysis_panel.set_document(self.active_doc)
            if ok:
                sec = tick_to_seconds(tick, self.active_doc.tempo_map,
                                      self.active_doc.ticks_per_beat)
                self._seek_playback(min(self.active_doc.duration_seconds, max(0.0, sec)))
            else:
                self.viewport_tabs.set_playhead(0.0, playing=False)

        self._refresh_diagnostics()
        self._update_patch_controls()

    def _manage_playback_soundfonts(self) -> None:
        if self._load_thread is None:
            self.playback_soundfont_bar.manage()

    # ── Active MIDI loading (background worker) ───────────────────────────────

    def _midi_dialog_directory(self) -> str:
        directory = self.settings.value(
            "session/last_midi_directory", "", type=str
        )
        if directory and Path(directory).is_dir():
            return directory
        return str(Path.home())

    def _restore_last_midi(self) -> None:
        if self.active_doc is not None or self._load_thread is not None:
            return

        remembered = self.settings.value(
            "session/last_midi_file", "", type=str
        )
        if remembered:
            path = Path(remembered)
            if path.is_file():
                self.load_midi_file(path)
                return

            self.log.appendPlainText(
                f"Previous MIDI file unavailable: {path}"
            )

        sample = Path(__file__).resolve().parents[2] / "sample.mid"
        if sample.is_file():
            self.load_midi_file(sample)

    def _remember_midi(self, path: Path) -> None:
        path = path.absolute()
        self.settings.setValue(
            "session/last_midi_file", str(path)
        )
        self.settings.setValue(
            "session/last_midi_directory", str(path.parent)
        )
        self.settings.sync()

    def open_midi_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open MIDI file", self._midi_dialog_directory(),
            "MIDI (*.mid *.midi *.kar);;All files (*)"
        )
        if path:
            self.load_midi_file(Path(path))

    def load_midi_file(self, path: Path) -> None:
        if self.batch_runner.is_running:
            self.log.appendPlainText("Finish or cancel rendering before opening another composition.")
            return
        if self._load_thread is not None:
            return

        if not self._confirm_discard_edits():
            return
        path = path.absolute()

        try:
            pending = WorkingMidi(path)
        except Exception as exc:
            self._on_midi_load_failed(str(exc))
            return

        self._pending_working_midi = pending
        self._stop_playback()
        self.analyze_composition_act.setEnabled(False)
        self.playback_soundfont_bar.setEnabled(False)
        self.log.appendPlainText(f"Analyzing MIDI: {path}")

        thread = QThread(self)
        worker = _MidiLoadWorker(
            pending.working_path, self.sf_stack
        )
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.finished.connect(
            self._on_midi_loaded,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.failed.connect(
            self._on_midi_load_failed,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(
            self._cleanup_load_thread,
            Qt.ConnectionType.QueuedConnection,
        )

        self._load_thread = thread
        self._load_worker = worker
        self._preparation_dialog = _PreparationDialog(path.name, self)
        worker.progress.connect(
            self._preparation_dialog.status.setText,
            Qt.ConnectionType.QueuedConnection,
        )
        self._update_patch_controls()
        self._preparation_dialog.show()
        thread.start()

    def _require_gui_thread(self) -> None:
        if QThread.currentThread() != self.thread():
            raise RuntimeError(
                "MIDI loading callback outside GUI thread"
            )

    @Slot(object)
    def _on_midi_loaded(self, doc: MidiDocument) -> None:
        self._require_gui_thread()

        pending = self._pending_working_midi

        if pending is None:
            raise RuntimeError("Loaded document has no working owner")

        previous = self._working_midi

        self._working_midi = pending
        self._pending_working_midi = None

        self.active_doc = doc
        self.active_midi_path = pending.working_path
        self.batch_runner.active_source_path = pending.source_path
        self._acoustic_diagnostics = []
        self.batch_runner.set_active_document(self.active_doc)
        self.setWindowTitle(f"MIDI Studio — {doc.filepath.name}")
        self.channel_panel.reset_toggles()
        self.channel_panel.set_document(doc)
        self.analysis_panel.set_document(doc)
        self.render_tabs.add_active_btn.setEnabled(True)
        self.export_brief_act.setEnabled(True)
        self.tabs.setCurrentWidget(self.analysis_panel)
        self.log.appendPlainText(
            f"Loaded {doc.filepath.name}: {doc.total_notes} notes, "
            f"{len(doc.channels)} channel(s), {doc.duration_bars} bars."
        )
        if not self._prepare_live_playback(doc):
            apply_soundfont_stack(doc, SoundFontStack())
            doc.brief_text = to_brief(doc)
            self.channel_panel.set_document(doc)
            self.analysis_panel.set_document(doc)
        self.viewport_tabs.set_document(doc)
        self._refresh_diagnostics()
        self._remember_midi(pending.source_path)

        if previous is not None:
            previous.close()

    @Slot(str)
    def _on_midi_load_failed(self, error_msg: str) -> None:
        self._require_gui_thread()

        if self._pending_working_midi is not None:
            self._pending_working_midi.close()
            self._pending_working_midi = None

        if self._preparation_dialog is not None:
            self._preparation_dialog.hide()
        self.log.appendPlainText(f"Failed to load MIDI: {error_msg}")
        QMessageBox.warning(self, "MIDI Studio", f"Could not load MIDI file:\n{error_msg}")

    @Slot()
    def _cleanup_load_thread(self) -> None:
        self._require_gui_thread()
        if self._load_thread is not None:
            self._load_thread.deleteLater()
            self._load_thread = None
        self._load_worker = None
        if self._preparation_dialog is not None:
            self._preparation_dialog.accept()
            self._preparation_dialog.deleteLater()
            self._preparation_dialog = None
        self.playback_soundfont_bar.setEnabled(True)

        self.analyze_composition_act.setEnabled(
            self.active_doc is not None
        )
        self._update_patch_controls()

    def _on_diagnostic_selected(self, diag: Diagnostic) -> None:
        self._seek_playback(diag.time_sec)

    def _on_acoustic_ready(self, midi_path: str, diags: list[Diagnostic]) -> None:
        if self.active_midi_path is None or Path(midi_path).resolve() != self.active_midi_path.resolve():
            return
        self._acoustic_diagnostics = list(diags)
        self._refresh_diagnostics()

    def _refresh_diagnostics(self) -> None:
        if self.active_doc is None:
            self.problems_panel.set_diagnostics([])
            self.viewport_tabs.set_diagnostics([])
            idx = self.tabs.indexOf(self.problems_panel)
            if idx >= 0:
                self.tabs.setTabText(idx, "Findings (0)")
            return

        symbolic = run_playability(self.active_doc, self.instrument_registry)
        diagnostics = coalesce_diagnostics([*symbolic, *self._acoustic_diagnostics])
        self.problems_panel.set_diagnostics(diagnostics)
        self.viewport_tabs.set_diagnostics(diagnostics)
        idx = self.tabs.indexOf(self.problems_panel)
        if idx >= 0:
            self.tabs.setTabText(idx, f"Findings ({len(diagnostics)})")

    # ── Live Playback ─────────────────────────────────────────────────────────

    def _prepare_live_playback(self, doc: MidiDocument) -> bool:
        self._sync_timer.stop()
        self.transport.set_duration(doc.duration_seconds)
        self.transport.set_playing(False)

        if not self.live_player.available:
            self.transport.set_enabled_state(False)
            self.play_pause_act.setEnabled(False)
            self.stop_act.setEnabled(False)
            self.playback_soundfont_bar.set_status("Live playback unavailable")
            return False

        config = capacity_config(self.render_tabs.to_playback_config(), doc.activity)
        self.log.appendPlainText(f"Playback voice capacity: {config.polyphony}")
        ok = self.live_player.load_midi(doc.filepath, config)
        self.transport.set_enabled_state(ok)
        self.play_pause_act.setEnabled(ok)
        self.stop_act.setEnabled(ok)
        self.playback_soundfont_bar.set_status(
            "Ready" if ok else "Playback load failed — see Log"
        )
        return ok

    def _patch_allowed(self) -> bool:
        return (
            self._working_midi is not None
            and self.active_doc is not None
            and self._pending_working_midi is None
            and self._load_thread is None
            and not self.batch_runner.is_running
            and not self.live_player.is_playing
            and not self.live_player.is_paused
        )

    def _update_patch_controls(self) -> None:
        self.channel_panel.set_patch_editing_enabled(self._patch_allowed())

    def _confirm_discard_edits(self) -> bool:
        if self._working_midi is None or not self._working_midi.dirty:
            return True
        return QMessageBox.question(
            self, "Unsaved MIDI changes",
            "Discard the unsaved changes to this composition?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) == QMessageBox.StandardButton.Discard

    @Slot(int, int)
    def _apply_patch(self, channel: int, program: int) -> None:
        if not self._patch_allowed():
            return
        owner = self._working_midi
        tick = self.live_player.current_tick()
        candidate_doc = None

        def validate(candidate):
            nonlocal candidate_doc
            candidate_doc = analyze_midi(candidate, sf_stack=self.sf_stack)
            if candidate_doc.channels[channel].program != program:
                raise ValueError("The MIDI reader did not recognize the selected program")
            candidate_doc.filepath = owner.working_path
            candidate_doc.brief_text = to_brief(candidate_doc)

        try:
            changed = owner.edit(
                lambda midi: substitute_program(midi, channel, program),
                validate=validate,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Instrument change", str(exc))
            return
        if not changed:
            return

        self.active_doc = doc = candidate_doc
        self._acoustic_diagnostics = []
        self.batch_runner.set_active_document(doc)
        self.setWindowTitle(f"MIDI Studio — {owner.source_path.name}" + (" *" if owner.dirty else ""))
        if not self._prepare_live_playback(doc):
            apply_soundfont_stack(doc, SoundFontStack())
            doc.brief_text = to_brief(doc)
        self.viewport_tabs.set_document(doc)
        self.channel_panel.set_document(doc)
        self.analysis_panel.set_document(doc)
        self._refresh_diagnostics()
        sec = tick_to_seconds(tick, doc.tempo_map, doc.ticks_per_beat)
        self._seek_playback(min(doc.duration_seconds, max(0.0, sec)))
        self._update_patch_controls()

    def _toggle_play_pause(self) -> None:
        if (self._load_thread is not None or self.active_doc is None or not self.live_player.available
                or not self.play_pause_act.isEnabled()):
            return
        if self.live_player.is_playing:
            self.live_player.pause()
            self._sync_timer.stop()
            self.transport.set_playing(False)
            self._sync_playback_ui()
        else:
            self.live_player.play()
            playing = self.live_player.is_playing
            self.transport.set_playing(playing)
            if playing:
                self._sync_timer.start()
            else:
                self._sync_timer.stop()
            self._sync_playback_ui()
        self._update_patch_controls()

    def _stop_playback(self) -> None:
        self.viewport_tabs.set_playhead(0.0, playing=False)
        self._sync_timer.stop()
        self.live_player.stop()
        self.transport.set_playing(False)
        self.transport.set_position(0.0, 1, 1)
        self._update_patch_controls()

    def _seek_playback(self, target_sec: float) -> None:
        if self.active_doc is None:
            return
        tick = seconds_to_tick(target_sec, self.active_doc.tempo_map, self.active_doc.ticks_per_beat)
        self.live_player.seek(tick)
        bar, beat = self._tick_to_bar_beat(tick, self.active_doc)
        self.transport.set_position(target_sec, bar, beat)
        self.viewport_tabs.set_playhead(target_sec, playing=self.live_player.is_playing)

    def _sync_playback_ui(self) -> None:
        if self.active_doc is None:
            return
        if self.live_player.poll_finished():
            return
        tick = self.live_player.current_tick()

        # Keep musical position within the score while
        # FluidSynth completes its natural release tail.
        measure_map = self.active_doc.measure_map

        if measure_map is not None:
            tick = max(0, min(tick, measure_map.total_ticks))

        sec = tick_to_seconds(tick, self.active_doc.tempo_map, self.active_doc.ticks_per_beat)
        bar, beat = self._tick_to_bar_beat(tick, self.active_doc)
        self.transport.set_position(sec, bar, beat)
        self.viewport_tabs.set_playhead(
            sec, playing=self.live_player.is_playing
        )

    def _on_playback_finished(self) -> None:
        self._sync_timer.stop()
        self.transport.set_playing(False)
        if self.active_doc is not None:
            doc = self.active_doc
            if doc.measure_map is not None:
                bar, beat = doc.measure_map.tick_to_bar_beat(
                    doc.measure_map.total_ticks
                )
            else:
                bar, beat = doc.duration_bars, 1
            self.transport.set_position(
                doc.duration_seconds, bar, beat
            )
            self.viewport_tabs.set_playhead(
                doc.duration_seconds, playing=False
            )

        self._update_patch_controls()

    def _on_mix_state_changed(self, vis: list[bool], muted: list[bool], solo: list[bool]) -> None:
        self.live_player.set_channel_mix(muted, solo)
        self.viewport_tabs.set_channel_mix(vis, muted, solo)

    @staticmethod
    def _tick_to_bar_beat(tick: int, doc: MidiDocument) -> tuple[int, int]:
        if doc.measure_map is not None:
            return doc.measure_map.tick_to_bar_beat(tick)

        beats_per_bar = doc.time_signatures[0].numerator if doc.time_signatures else 4
        total_beats = tick / max(1, doc.ticks_per_beat)
        bar = int(total_beats // beats_per_bar) + 1
        beat = int(total_beats % beats_per_bar) + 1
        return bar, beat

    def _on_transport_gain_changed(self, gain: float) -> None:
        if abs(self.render_tabs.gain.value() - gain) > 1e-4:
            self.render_tabs.gain.blockSignals(True)
            self.render_tabs.gain.setValue(gain)
            self.render_tabs.gain.blockSignals(False)
        self.live_player.apply_synth_config(self.render_tabs.to_playback_config())

    def _on_synth_config_changed(self) -> None:
        self.transport.set_gain(self.render_tabs.gain.value())
        self.live_player.apply_synth_config(self.render_tabs.to_playback_config())

    # ── Export & Queue ────────────────────────────────────────────────────────

    def show_analysis_context(self) -> None:
        if self.active_doc is None:
            return

        if self._load_thread is not None:
            return

        # Use the successfully loaded document, rather
        # than the path of a potentially failed load.
        path = Path(self.active_doc.filepath)

        try:
            dialog = AnalysisContextDialog(
                path, parent=self,
                prepared=self.active_doc.prepared_analysis,
            )

            dialog.exec()
            dialog.deleteLater()

        except Exception as exc:
            QMessageBox.warning(
                self,
                "Analysis Context",
                str(exc),
            )

    def export_brief_dialog(self) -> None:
        if self.active_doc is None:
            return
        default_name = f"{self.active_doc.filepath.stem}_brief.txt"
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Export Musical Brief", default_name, "Text files (*.txt);;All files (*)"
        )
        if out_path:
            Path(out_path).write_text(self.active_doc.brief_text, encoding="utf-8")
            self.log.appendPlainText(f"Exported brief to {out_path}")

    def _add_active_to_queue(self) -> None:
        if self._working_midi is not None:
            self.render_tabs.midi_list.add_paths(
                [ACTIVE_RENDER_ENTRY], dedupe=True,
            )

    # ── Drag and drop ─────────────────────────────────────────────────────────

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith((".mid", ".midi", ".kar")):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            local = Path(url.toLocalFile())
            if local.suffix.lower() in (".mid", ".midi", ".kar"):
                self.load_midi_file(local)
                event.acceptProposedAction()
                return

    # ── Batch rendering ───────────────────────────────────────────────────────

    def show_render_dialog(self) -> None:
        self.render_dialog.show()
        self.render_dialog.raise_()
        self.render_dialog.activateWindow()

    def _validate_render_inputs(self) -> Optional[tuple[list[str], object, object]]:
        if self._load_thread is not None or self.batch_runner.is_running:
            return None
        synth = self.render_tabs.to_synth_config()
        opts = self.render_tabs.to_render_options()
        midis = self.render_tabs.midi_list.items()
        if ACTIVE_RENDER_ENTRY in midis:
            if self._working_midi is None:
                QMessageBox.warning(self, "MIDI Studio", "No active composition.")
                return None
            midis = [
                str(self._working_midi.working_path)
                if item == ACTIVE_RENDER_ENTRY else item
                for item in midis
            ]

        if opts.file_type == "mp3" and find_mp3_encoder()[0] is None:
            QMessageBox.warning(
                self,
                "MIDI Studio",
                f"MP3 output needs ffmpeg or lame.\nInstall with: {install_hint('mp3')}",
            )
            return None

        if not find_fluidsynth_cli():
            QMessageBox.warning(
                self,
                "MIDI Studio",
                f"fluidsynth was not found on PATH.\nInstall with: {install_hint('fluidsynth')}",
            )
            return None

        if not synth.soundfonts or not midis:
            QMessageBox.information(
                self,
                "MIDI Studio",
                "Add at least one SoundFont and one MIDI file to the Render Queue.",
            )
            return None

        return midis, synth, opts

    def _start_render(self) -> None:
        if self._load_thread is not None:
            return
        validated = self._validate_render_inputs()
        if not validated:
            return
        midis, synth, opts = validated
        self.show_render_dialog()
        self.batch_runner.set_active_document(self.active_doc)
        self.batch_runner.start_batch(midis, synth, opts)

    def _show_command(self) -> None:
        validated = self._validate_render_inputs()
        if not validated:
            return
        midis, synth, opts = validated
        self.render_dialog.hide()
        self.tabs.setCurrentWidget(self.log)
        self.raise_()
        self.activateWindow()
        for line in self.batch_runner.preview_command(midis[0], synth, opts):
            self.log.appendPlainText(line)

    def _on_progress(self, completed: int, total: int) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(completed)

    def _set_running(self, running: bool) -> None:
        self.render_btn.setEnabled(not running)
        self.cancel_btn.setEnabled(running)
        self._update_patch_controls()

        self.render_dialog.setWindowTitle(
            "Render MIDI to Audio (Running)" if running else "Render MIDI to Audio"
        )
        self.open_render_btn.setText("Render (Running)..." if running else "Render...")

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "About MIDI Studio",
            "MIDI Studio (Baseline 1)\n"
            "Interactive MIDI workbench built on PySide6, FluidSynth, and OpenGL 3.3.",
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.batch_runner.is_running:
            self.log.appendPlainText("Finish or cancel rendering before closing MIDI Studio.")
            event.ignore()
            return
        # Do not release a document while its loader is active.
        if self._load_thread is not None:
            event.ignore()
            return

        if not self._confirm_discard_edits():
            event.ignore()
            return
        self._sync_timer.stop()
        self.live_player.shutdown()
        self.render_tabs.save_settings()
        self.settings.setValue(
            "layout/instrument_splitter",
            self._instrument_splitter.saveState(),
        )
        self.settings.setValue(
            "layout/workspace_splitter",
            self._workspace_splitter.saveState(),
        )
        self.settings.sync()
        if self.batch_runner.is_running:
            self.batch_runner.cancel()
        if self._pending_working_midi is not None:
            self._pending_working_midi.close()
            self._pending_working_midi = None

        if self._working_midi is not None:
            self._working_midi.close()
            self._working_midi = None

        super().closeEvent(event)
