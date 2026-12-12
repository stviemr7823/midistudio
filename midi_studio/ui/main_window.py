"""Main 3-zone workbench window for MIDI Studio."""

from __future__ import annotations

from pathlib import Path
from dataclasses import replace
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
from midi_studio.midi.metadata import read_metadata, update_metadata
from midi_studio.ui.metadata_dialog import MetadataDialog
from midi_studio.audio.polyphony import capacity_config
from midi_studio.audio.patch_assignments import PatchAssignments, canonical_path
from midi_studio.ui.patch_dialog import PatchDialog
from midi_studio.audio.patch_storage import (load_assignments, save_assignments, missing_soundfonts, patch_path)
from midi_studio.playback.live_player import LiveFluidPlayer
from midi_studio.platform_env import find_fluidsynth_cli, find_mp3_encoder, install_hint
from midi_studio.render.batch_runner import BatchRenderRunner
from midi_studio.ui.analysis_panel import AnalysisPanel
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
from midi_studio.ui.analysis_context import AnalysisContextDialog, prepare_analysis, default_database
from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine.melodic_compact_service import CompactMelodicService
from midi_studio.engine.melodic_background import MelodicBackground
from midi_studio.engine.melodic_projection_background import ProjectionBackground
from midi_studio.engine.melodic_working import WorkingMelodicEvidence
from midi_studio.ui.analyzed_files import remember_analyzed_file


ACTIVE_RENDER_ENTRY = "Active composition"


def _prepare_transaction_document(candidate, owner, sf_stack):
    """Prepare a validated candidate for the existing working-document owner."""
    candidate_doc = analyze_midi(candidate, sf_stack=sf_stack)
    candidate_doc.filepath = owner.working_path
    candidate_doc.display_path = owner.source_path
    candidate_doc.prepared_analysis = None
    candidate_doc.brief_text = to_brief(candidate_doc)
    return candidate_doc


def explicit_playback_config(config, assignments):
    """Load extra libraries first; preserve default stack priority."""
    defaults = tuple(dict.fromkeys(canonical_path(p) for p in config.soundfonts))
    if not defaults:
        raise ValueError("Select a default playback SoundFont first.")
    extra = tuple(p for p in assignments.required_soundfonts() if p not in defaults)
    return replace(config, soundfonts=list(extra + defaults))


class _WorkerMelodicService:
    """Open the store in the worker, never on the GUI thread."""
    def __init__(self, database):
        self.database = database

    def get_or_analyze(self, data):
        return CompactMelodicService(EvidenceStore(self.database)).get_or_analyze(data)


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
        self._patch_assignments = PatchAssignments()
        self._saved_patch_assignments = PatchAssignments()
        self._patch_labels = {}
        self._working_midi: Optional[WorkingMidi] = None
        self._pending_working_midi: Optional[WorkingMidi] = None
        self.sf_stack: SoundFontStack = SoundFontStack()
        self._load_thread: Optional[QThread] = None
        self._load_worker: Optional[_MidiLoadWorker] = None
        self._preparation_dialog = None
        self._melodic_binding = None
        self._melodic_coordinator = None
        self._melodic_start_pending = False
        self._melodic_preparing = False
        self._melodic_edit_pending = False
        self._melodic_timer = QTimer(self)
        self._melodic_timer.setInterval(100)
        self._melodic_timer.timeout.connect(self._poll_melodic_preparation)
        self._projection_coordinator = ProjectionBackground()
        self._projection_timer = QTimer(self)
        self._projection_timer.setInterval(100)
        self._projection_timer.timeout.connect(self._poll_melodic_projection)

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

        self.save_act = QAction("&Save", self)
        self.save_act.setShortcut(QKeySequence.StandardKey.Save)
        self.save_act.setEnabled(False)
        self.save_act.triggered.connect(lambda: self._save_midi())
        file_menu.addAction(self.save_act)
        self.save_as_act = QAction("Save &As...", self)
        self.save_as_act.setShortcut(QKeySequence.StandardKey.SaveAs)
        self.save_as_act.setEnabled(False)
        self.save_as_act.triggered.connect(lambda: self._save_midi_as())
        file_menu.addAction(self.save_as_act)
        self.revert_act = QAction("Revert to Saved...", self)
        self.revert_act.setEnabled(False)
        self.revert_act.triggered.connect(self._revert_midi)
        file_menu.addAction(self.revert_act)
        file_menu.addSeparator()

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

        edit_menu = menu_bar.addMenu("&Edit")

        self.undo_act = QAction("&Undo", self)
        self.undo_act.setShortcut(
            QKeySequence("Ctrl+Z")
        )
        self.undo_act.setEnabled(False)
        self.undo_act.triggered.connect(
            self._undo_transaction
        )
        edit_menu.addAction(self.undo_act)

        self.redo_act = QAction("&Redo", self)
        self.redo_act.setShortcuts([
            QKeySequence("Ctrl+Shift+Z"),
            QKeySequence("Ctrl+Y"),
        ])
        self.redo_act.setEnabled(False)
        self.redo_act.triggered.connect(
            self._redo_transaction
        )
        edit_menu.addAction(self.redo_act)

        edit_menu.addSeparator()

        self.edit_metadata_act = QAction("Edit &Metadata...", self)
        self.edit_metadata_act.setEnabled(False)
        self.edit_metadata_act.triggered.connect(self._edit_metadata)
        edit_menu.addAction(self.edit_metadata_act)
        edit_menu.addSeparator()
        edit_menu.addAction(
            "Performance Editor…",
            lambda: self.viewport_tabs.open_performance_editor(),
        )

        view_menu = menu_bar.addMenu("&View")
        from midi_studio.ui.audio_effects import (AudioEffectsDialog, REVERB_PROFILES,
            load_config, save_config, merge_parts)
        from midi_studio.playback.fluid_ladspa import discover
        def effects_stopped():
            if (self._load_thread is not None or self.live_player.is_playing
                    or self.live_player.is_paused):
                QMessageBox.information(self, "Audio Effects", "Stop playback before changing audio effects.")
                return False
            return True
        def refresh_effects():
            self.render_tabs.refresh_acoustic_summary()
            if self.active_doc is not None:
                self._stop_playback()
                self._prepare_live_playback(self.active_doc)
        def show_audio_effects():
            if effects_stopped() and AudioEffectsDialog(self, settings=self.settings).exec() == QDialog.DialogCode.Accepted:
                refresh_effects()
        def apply_reverb_selection(engine=False):
            try:
                if not effects_stopped():
                    return
                current = load_config(self.settings)
                if engine:
                    key = self.render_tabs.reverb_engine.currentData()
                    if key == current.reverb:
                        return
                    from midi_studio.playback.ladspa_config import EffectsConfig
                    profile = next((v for v in REVERB_PROFILES.values() if v.reverb == key), EffectsConfig((), key))
                else:
                    name = self.render_tabs.acoustic_preset.currentData()
                    if name is None:
                        return
                    profile = REVERB_PROFILES[name]
                config = merge_parts(profile, current)
                paths = discover()
                missing = [k for k in (*config.chain, config.reverb) if k and not paths.get(k)]
                if missing:
                    raise ValueError("Missing plugin libraries: " + ", ".join(missing))
                config.resolved(float(self.render_tabs.rate.currentText()))
                save_config(self.settings, config)
                refresh_effects()
            except (ValueError, OSError, TypeError, KeyError) as exc:
                QMessageBox.warning(self, "Audio Effects", str(exc))
            finally:
                self.render_tabs.refresh_acoustic_summary()
        self.render_tabs.reverb_engine.activated.connect(lambda _i: apply_reverb_selection(True))
        self.render_tabs.acoustic_preset.activated.connect(lambda _i: apply_reverb_selection())
        def show_effect_section(domain):
            if effects_stopped() and AudioEffectsDialog(self, settings=self.settings, domain=domain,
                    sample_rate=float(self.render_tabs.rate.currentText())).exec() == QDialog.DialogCode.Accepted:
                refresh_effects()
        self.render_tabs.acoustic_configure.clicked.connect(lambda: show_effect_section("insert"))
        self.render_tabs.alternative_configure.clicked.connect(lambda: show_effect_section("reverb"))
        view_menu.addAction("Audio Effects…", show_audio_effects)
        from midi_studio.ui.fluid_diagnostics import FluidDiagnosticsDialog
        def show_fluid_diagnostics():
            dialog = getattr(self, "_fluid_diagnostics_dialog", None)
            if dialog is None:
                dialog = FluidDiagnosticsDialog(self.live_player, self)
                self._fluid_diagnostics_dialog = dialog
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()
        view_menu.addAction("FluidSynth Diagnostics…", show_fluid_diagnostics)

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
            "Musical Review...", self
        )

        self.analyze_composition_act.setEnabled(False)

        self.analyze_composition_act.triggered.connect(
            self.show_analysis_context
        )

        analysis_menu.addAction(
            self.analyze_composition_act
        )

        self.summary_act = analysis_menu.addAction("Summary…", lambda: self.show_analysis_context("summary"))
        self.detail_act = analysis_menu.addAction("Detailed Report…", lambda: self.show_analysis_context("detail"))
        self.inspection_act = analysis_menu.addAction(
            "MIDI Inspection…",
            lambda: self.show_analysis_context("inspection"),
        )
        self.musical_chat_act = analysis_menu.addAction("Musical Chat…", self.show_musical_chat)
        self.musical_chat_act.setEnabled(False)
        analysis_menu.addSeparator()
        self.rerun_act = analysis_menu.addAction("Re-run Analysis…", self._rerun_analysis)
        analysis_menu.aboutToShow.connect(self._update_analysis_menu)
        self.summary_act.setEnabled(False)
        self.detail_act.setEnabled(False)
        self.inspection_act.setEnabled(False)
        self.rerun_act.setEnabled(False)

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
        self.channel_panel.soundfont_patch_requested.connect(self._assign_soundfont_patch)

        self.transport.play_pause_clicked.connect(self._toggle_play_pause)
        self.transport.stop_clicked.connect(self._stop_playback)
        self.transport.seek_requested.connect(self._seek_playback)

        performance_window = (
            self.viewport_tabs.performance_window
        )

        performance_window.undo_act.triggered.connect(
            self._undo_transaction
        )

        performance_window.redo_act.triggered.connect(
            self._redo_transaction
        )

        workspace = performance_window.workspace

        self._tempo_pending = None
        self._contour_source = None
        self._dynamics_pending = None
        workspace.dynamics_point_source_requested.connect(self._load_dynamics_points)
        workspace.dynamics_point_edit_requested.connect(self._edit_dynamics_point)
        workspace.dynamics_draw_begin_requested.connect(self._begin_dynamics_draw_transaction)
        workspace.dynamics_preview_requested.connect(self._preview_dynamics_transaction)
        workspace.dynamics_apply_requested.connect(self._apply_dynamics_transaction)
        workspace.dynamics_cancel_requested.connect(self._cancel_dynamics_transaction)

        workspace.point_source_requested.connect(self._load_point_source)
        workspace.point_edit_requested.connect(self._edit_tempo_point)

        performance_window.event_map_view.tempo_edit_requested.connect(
            self._edit_event_map_tempo
        )

        performance_window.event_map_view.controller_edit_requested.connect(
            self._edit_event_map_controller
        )
        performance_window.event_map_view.program_edit_requested.connect(
            self._edit_event_map_program
        )

        performance_window.event_map_view.controller_insert_requested.connect(
            self._insert_event_map_controller)
        performance_window.event_map_view.controller_delete_requested.connect(
            self._delete_event_map_controller)

        performance_window.event_map_view.initial_effects_requested.connect(
            self._edit_initial_effects
        )

        workspace.contour_begin_requested.connect(
            self._begin_contour_transaction
        )

        workspace.tempo_preview_requested.connect(
            self._preview_tempo_transaction
        )

        workspace.tempo_apply_requested.connect(
            self._apply_tempo_transaction
        )

        workspace.tempo_cancel_requested.connect(
            self._cancel_tempo_transaction
        )

        workspace.enable_compact_editor()
        performance_window.promote_compact_menu()

        editor_transport = performance_window.transport

        self.transport.mirror_state_to(editor_transport)

        editor_transport.play_pause_clicked.connect(
            self._toggle_play_pause
        )

        editor_transport.stop_clicked.connect(
            self._stop_playback
        )

        editor_transport.seek_requested.connect(
            self._seek_playback
        )

        editor_transport.gain_changed.connect(
            self._on_performance_gain_changed
        )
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
        if self._load_thread is not None or self._melodic_preparing:
            return

        if not self._confirm_discard_edits():
            return
        path = path.absolute()

        try:
            pending_assignments = load_assignments(path)
            pending = WorkingMidi(path)
        except Exception as exc:
            self._on_midi_load_failed(str(exc))
            return

        self._pending_patch_assignments = pending_assignments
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

        MainWindow._invalidate_musical_chat(self)
        self._working_midi = pending
        self._pending_working_midi = None

        self.active_doc = doc
        self._patch_assignments = getattr(self, "_pending_patch_assignments", PatchAssignments())
        self._saved_patch_assignments = self._patch_assignments
        MainWindow._restore_patch_labels(self)
        doc.display_path = pending.source_path
        self.active_midi_path = pending.working_path
        self.batch_runner.active_source_path = pending.source_path
        self._acoustic_diagnostics = []
        self.batch_runner.set_active_document(self.active_doc)
        self.setWindowTitle(f"MIDI Studio — {doc.filepath.name}")
        missing = missing_soundfonts(self._patch_assignments)
        if missing:
            QMessageBox.warning(self, "Missing SoundFonts", "Saved patch assignments retained; playback may be unavailable:\n" + "\n".join(missing))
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
        if doc.prepared_analysis is not None:
            try:
                remember_analyzed_file(self.settings, pending.source_path)
            except Exception as exc:
                self.log.appendPlainText(f"Could not retain analyzed-file history: {exc}")

        if previous is not None:
            previous.close()

        # Only successful adoption supersedes the previous document.
        MainWindow._clear_melodic_projection(self)
        if self._melodic_coordinator is not None:
            self._melodic_coordinator.cancel()
        self._melodic_edit_pending = False
        self._melodic_timer.stop()
        self._melodic_binding = None
        self._melodic_start_pending = True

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
        if self._melodic_start_pending:
            self._melodic_start_pending = False
            self._start_melodic_preparation()
        else:
            self._finish_open_preparation()

    def _start_melodic_preparation(self):
        self._require_gui_thread()
        self._melodic_preparing = True
        try:
            if self._preparation_dialog is not None:
                self._preparation_dialog.status.setText("Preparing melodic evidence…")
            self._melodic_binding = WorkingMelodicEvidence(self._working_midi)
            if self._melodic_coordinator is None:
                self._melodic_coordinator = MelodicBackground(
                    _WorkerMelodicService(default_database()))
            self._melodic_coordinator.request(self._melodic_binding)
            self._melodic_timer.start()
        except Exception as exc:
            if self._melodic_coordinator is not None:
                self._melodic_coordinator.cancel()
            self._melodic_binding = None
            self.log.appendPlainText(f"Melodic evidence unavailable ({type(exc).__name__}).")
            self._finish_open_preparation()

    def _request_melodic_edit(self, owner):
        """Refresh effective bytes without blocking ordinary document actions."""
        self._require_gui_thread()
        if owner is not self._working_midi:
            return
        try:
            binding = self._melodic_binding
            if binding is None or binding.document is not owner:
                binding = WorkingMelodicEvidence(owner)
                self._melodic_binding = binding
            if binding.current is not None:
                MainWindow._request_melodic_projection(self)
                return
            MainWindow._clear_melodic_projection(self)
            if self._melodic_coordinator is None:
                self._melodic_coordinator = MelodicBackground(
                    _WorkerMelodicService(default_database()))
            self._melodic_coordinator.request(binding)
            self._melodic_edit_pending = True
            self._melodic_timer.start()
        except Exception as exc:
            if self._melodic_coordinator is not None:
                self._melodic_coordinator.cancel()
            self._melodic_binding = None
            self._melodic_edit_pending = False
            self._melodic_timer.stop()
            self.log.appendPlainText(f"Melodic evidence unavailable ({type(exc).__name__}).")

    @Slot()
    def _poll_melodic_preparation(self):
        self._require_gui_thread()
        opening = self._melodic_preparing
        if not opening and not getattr(self, "_melodic_edit_pending", False):
            return
        try:
            outcome = self._melodic_coordinator.poll()
            if outcome is None:
                return
            if outcome.status == "ready":
                self.log.appendPlainText("Melodic evidence ready.")
                MainWindow._request_melodic_projection(self)
            else:
                self._melodic_binding = None
                reason = type(outcome.error).__name__ if outcome.error else outcome.status
                self.log.appendPlainText(f"Melodic evidence unavailable ({reason}).")
        except Exception as exc:
            self._melodic_coordinator.cancel()
            self._melodic_binding = None
            self.log.appendPlainText(f"Melodic evidence unavailable ({type(exc).__name__}).")
        self._melodic_edit_pending = False
        self._melodic_timer.stop()
        if opening:
            self._finish_open_preparation()

    def _clear_melodic_projection(self):
        coordinator = getattr(self, "_projection_coordinator", None)
        if coordinator is None:
            return
        self._projection_timer.stop()
        coordinator.clear()
        self.viewport_tabs.melodic_analysis_view.clear_projection()

    def _request_melodic_projection(self):
        coordinator = getattr(self, "_projection_coordinator", None)
        if coordinator is None:
            return
        try:
            binding = self._melodic_binding
            if binding is None or binding.document is not self._working_midi:
                MainWindow._clear_melodic_projection(self)
                return
            if coordinator.request(binding):
                self._projection_timer.start()
            elif coordinator.current is not None:
                MainWindow._deliver_melodic_projection(self)
        except Exception as exc:
            MainWindow._clear_melodic_projection(self)
            self.log.appendPlainText(f"Melodic display unavailable ({type(exc).__name__}).")

    def _deliver_melodic_projection(self):
        binding = self._melodic_binding
        if binding is None or binding.document is not self._working_midi:
            return
        snapshot = binding.current
        projection = self._projection_coordinator.current
        if snapshot is None or projection is None:
            return
        self.viewport_tabs.melodic_analysis_view.set_projection(
            projection, document=self.active_doc, source_id=snapshot.source_id,
            analysis_id=snapshot.analysis_id)

    @Slot()
    def _poll_melodic_projection(self):
        self._require_gui_thread()
        coordinator = self._projection_coordinator
        if coordinator is None:
            return
        try:
            outcome = coordinator.poll()
            if outcome is None:
                return
            self._projection_timer.stop()
            if outcome == "ready":
                MainWindow._deliver_melodic_projection(self)
            else:
                MainWindow._clear_melodic_projection(self)
        except Exception as exc:
            MainWindow._clear_melodic_projection(self)
            self.log.appendPlainText(f"Melodic display unavailable ({type(exc).__name__}).")

    def _stop_melodic_preparation(self):
        coordinator = getattr(self, "_projection_coordinator", None)
        if coordinator is not None:
            MainWindow._clear_melodic_projection(self)
            coordinator.close()
            self._projection_coordinator = None
        self._require_gui_thread()
        self._melodic_timer.stop()
        self._melodic_preparing = False
        self._melodic_edit_pending = False
        self._melodic_start_pending = False
        self._melodic_binding = None
        if self._melodic_coordinator is not None:
            # Running jobs own immutable bytes and a path-only service.
            self._melodic_coordinator.close(wait=False)
            self._melodic_coordinator = None
        if self._preparation_dialog is not None:
            self._preparation_dialog.accept()
            self._preparation_dialog.deleteLater()
            self._preparation_dialog = None

    def _finish_open_preparation(self):
        if not getattr(self, "_melodic_edit_pending", False):
            self._melodic_timer.stop()
        self._melodic_preparing = False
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
        from midi_studio.ui.audio_effects import load_config
        try:
            effects = load_config(self.settings)
        except (ValueError, TypeError, KeyError) as exc:
            self.log.appendPlainText(f"Invalid Audio Effects configuration: {exc}. Restore standard synthesis in Audio Effects.")
            ok = False
        else:
            assignments = getattr(self, "_patch_assignments", PatchAssignments())
            if assignments.entries:
                try:
                    config = explicit_playback_config(config, assignments)
                    ok = self.live_player.load_midi(
                        doc.filepath, config, effects, assignments=assignments)
                except ValueError as exc:
                    self.log.appendPlainText(str(exc))
                    ok = False
            else:
                ok = self.live_player.load_midi(doc.filepath, config, effects)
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
            and getattr(self, "_melodic_preparing", False) is not True
            and not self.batch_runner.is_running
            and not self.live_player.is_playing
            and not self.live_player.is_paused
        )

    def _update_patch_controls(self) -> None:
        self.channel_panel.set_patch_editing_enabled(self._patch_allowed())
        self.edit_metadata_act.setEnabled(self._metadata_allowed())
        self.save_act.setEnabled(self._patch_allowed())
        self.save_as_act.setEnabled(self._patch_allowed())
        self.revert_act.setEnabled(self._patch_allowed())

        if hasattr(self, "undo_act"):
            MainWindow._update_history_controls(self)

        if hasattr(self, "_tempo_pending"):
            performance_window = (
                self.viewport_tabs.performance_window
            )

            allowed = MainWindow._history_allowed(self)

            performance_window.workspace.set_tempo_edit_allowed(
                allowed
            )

            if hasattr(performance_window, "event_map_view"):

                performance_window.event_map_view.set_tempo_edit_allowed(
                    allowed
                )
                performance_window.event_map_view.set_initial_effects_allowed(
                    self._patch_allowed()
                )

    def _history_allowed(self):
        if self._patch_allowed():
            return True

        return (
            self._working_midi is not None
            and self.active_doc is not None
            and self._pending_working_midi is None
            and self._load_thread is None
            and getattr(self, "_melodic_preparing", False) is not True
            and not self.batch_runner.is_running
            and not self.live_player.is_playing
            and self.live_player.is_paused
        )

    def _update_history_controls(self):
        owner = self._working_midi
        allowed = MainWindow._history_allowed(self)

        can_undo = bool(
            allowed and owner is not None
            and owner.can_undo
        )

        can_redo = bool(
            allowed and owner is not None
            and owner.can_redo
        )

        undo_label = (
            owner.undo_label
            if owner is not None
            else None
        )

        redo_label = (
            owner.redo_label
            if owner is not None
            else None
        )

        undo_text = (
            f"Undo {undo_label}"
            if undo_label else "Undo"
        )

        redo_text = (
            f"Redo {redo_label}"
            if redo_label else "Redo"
        )

        self.undo_act.setText(undo_text)
        self.redo_act.setText(redo_text)

        self.undo_act.setEnabled(can_undo)
        self.redo_act.setEnabled(can_redo)

        self.undo_act.setToolTip(undo_text)
        self.redo_act.setToolTip(redo_text)

        self.viewport_tabs.performance_window.set_history_state(
            can_undo,
            can_redo,
            undo_text,
            redo_text,
        )

    def _cancel_tempo_transaction(self):
        self._tempo_pending = None
        self._contour_source = None

    def _begin_contour_transaction(self):
        import mido

        self._contour_source = None

        if not MainWindow._history_allowed(self):
            return

        owner = self._working_midi

        workspace = (
            self.viewport_tabs.performance_window.workspace
        )

        try:
            midi = mido.MidiFile(
                str(owner.working_path)
            )
        except Exception as exc:
            workspace.set_tempo_preview(
                None, str(exc)
            )
            return

        self._contour_source = (
            owner,
            owner.revision,
            owner.fingerprint,
            workspace.canvas.selection,
            midi,
        )

    def _preview_tempo_transaction(self, request):
        import mido

        from midi_studio.midi.tempo_edit import (
            plan_set_tempo,
            plan_scale_tempo,
            plan_tempo_ramp,
            plan_tempo_contour,
            composition_extent,
        )

        workspace = (
            self.viewport_tabs.performance_window.workspace
        )

        self._tempo_pending = None

        if not MainWindow._history_allowed(self):
            workspace.set_tempo_preview(
                None, "Editing unavailable"
            )
            return

        owner = self._working_midi

        selection, mode, first, final = request

        if selection != workspace.canvas.selection:
            workspace.set_tempo_preview(
                None, "Selection changed"
            )
            return

        try:
            if mode == "contour":
                captured = getattr(
                    self, "_contour_source", None
                )

                if (
                    captured is None
                    or captured[0] is not owner
                    or captured[1] != owner.revision
                    or captured[2] != owner.fingerprint
                    or captured[3] != selection
                ):
                    raise RuntimeError(
                        "Drawing source expired"
                    )

                midi = captured[4]

            else:
                midi = mido.MidiFile(
                    str(owner.working_path)
                )

            start = selection.start_tick

            end = min(
                selection.end_tick,
                composition_extent(midi),
            )

            if mode == "set":
                plan = plan_set_tempo(
                    midi, start, end, first
                )

                label = "Set Tempo"

            elif mode == "scale":
                plan = plan_scale_tempo(
                    midi, start, end, first / 100.0
                )

                label = "Scale Tempo"

            elif mode == "ramp":
                plan = plan_tempo_ramp(
                    midi, start, end, first, final
                )

                label = "Tempo Ramp"

            elif mode == "contour":
                plan = plan_tempo_contour(
                    midi,
                    start,
                    end,
                    first,
                )

                label = "Draw Tempo Contour"

            else:
                raise ValueError(
                    "Unknown tempo operation"
                )

        except Exception as exc:
            workspace.set_tempo_preview(
                None, str(exc)
            )
            return

        if not plan.changed:
            workspace.set_tempo_preview(
                None, "No tempo change"
            )
            return

        self._tempo_pending = (
            owner,
            owner.revision,
            owner.fingerprint,
            selection,
            plan,
            label,
        )

        workspace.set_tempo_preview(
            plan.proposed_events,
            "Preview — not applied",
        )

    def _load_point_source(self):
        import mido
        from midi_studio.midi.tempo_points import explicit_tempo_points
        workspace = self.viewport_tabs.performance_window.workspace
        self._point_source = None
        if not MainWindow._history_allowed(self):
            return
        owner = self._working_midi
        try:
            midi = mido.MidiFile(str(owner.working_path))
            points = explicit_tempo_points(midi)
            token = object()
            self._point_source = (token, owner, owner.revision, owner.fingerprint, midi)
            workspace.canvas.set_explicit_points(points, token)
            workspace.tempo_status.setText("Select or insert a tempo point")
        except Exception as exc:
            workspace.set_tempo_preview(None, str(exc))

    def _edit_tempo_point(self, request):
        from midi_studio.midi.tempo_points import (
            plan_insert_tempo_point, plan_move_tempo_point, plan_delete_tempo_point,
        )
        workspace = self.viewport_tabs.performance_window.workspace
        self._tempo_pending = None
        token, mode, target, tick, bpm, commit = request
        source = getattr(self, "_point_source", None)
        if not MainWindow._history_allowed(self) or source is None:
            workspace.set_tempo_preview(None, "Editing unavailable")
            return
        saved_token, owner, revision, fingerprint, midi = source
        if (token is not saved_token or owner is not self._working_midi
                or owner.revision != revision or owner.fingerprint != fingerprint):
            workspace.set_tempo_preview(None, "Point source expired")
            return
        try:
            if mode == "insert":
                plan = plan_insert_tempo_point(midi, tick, bpm)
                label = "Insert Tempo Point"
            elif mode == "move":
                plan = plan_move_tempo_point(midi, target, tick=tick, bpm=bpm)
                label = "Move Tempo Point"
            elif mode == "delete":
                plan = plan_delete_tempo_point(midi, target)
                label = "Delete Tempo Point"
            else:
                raise ValueError("Unknown point operation")
        except Exception as exc:
            workspace.set_tempo_preview(None, str(exc))
            return
        if not plan.changed:
            workspace.set_tempo_preview(None, "No tempo change")
            return
        self._tempo_pending = (owner, revision, fingerprint, None, plan, label)
        workspace.set_tempo_preview(plan.proposed_events, "Point preview")
        if commit:
            MainWindow._apply_tempo_transaction(self)

    def _edit_event_map_tempo(self, request):
        """Apply a selected explicit Event Map tempo declaration."""

        import mido

        from midi_studio.midi.tempo_points import (
            explicit_tempo_points,
            plan_move_tempo_point,
        )

        performance_window = (
            self.viewport_tabs.performance_window
        )

        view = performance_window.event_map_view

        owner = self._working_midi

        if (
            owner is None
            or not MainWindow._history_allowed(self)
        ):

            view.status.setText(
                "Tempo editing unavailable"
            )

            return False

        try:

            document, fingerprint, item, bpm = request

            if (
                document is not self.active_doc
                or document is not view._document
                or fingerprint != owner.fingerprint
                or fingerprint != view._source_fingerprint
                or view.canvas.event_map is None
                or view.canvas.selected_identity != item.identity
                or item.family != "tempo"
            ):

                raise RuntimeError(
                    "Event Map selection expired"
                )

            if view.canvas.event_map.event(
                item.identity
            ) != item:

                raise RuntimeError(
                    "Event Map source expired"
                )

            revision = owner.revision

            midi = mido.MidiFile(
                str(owner.working_path)
            )

            points = explicit_tempo_points(midi)

            target = next(
                (
                    point for point in points

                    if (
                        (point.track, point.index)
                        == item.identity

                        and point.tick == item.tick

                        and point.tempo
                        == item.event.value("tempo")
                    )
                ),
                None,
            )

            if target is None:

                raise RuntimeError(
                    "Selected tempo no longer exists"
                )

            plan = plan_move_tempo_point(
                midi,
                target,
                bpm=bpm,
            )

            if not plan.changed:

                view.status.setText(
                    "No tempo change"
                )

                return False

            if (
                owner is not self._working_midi
                or owner.revision != revision
                or owner.fingerprint != fingerprint
            ):

                raise RuntimeError(
                    "Working document changed"
                )

        except Exception as exc:

            view.status.setText(
                f"Tempo edit rejected: {exc}"
            )

            return False

        canvas = view.canvas

        navigation = (
            canvas.zoom,
            canvas.start_tick,
            view.scroll.verticalScrollBar().value(),
        )

        identity = item.identity

        self._tempo_pending = (
            owner,
            revision,
            fingerprint,
            None,
            plan,
            "Edit Tempo Event",
        )

        changed = MainWindow._apply_tempo_transaction(
            self
        )

        if not changed:

            self._tempo_pending = None

            view.status.setText(
                "Tempo edit not applied"
            )

            return False

        # The shared transaction refresh normally
        # invalidates the map through set_document().
        # Explicitly check the source before restoring
        # the user's inspection context.

        if (
            view._document is not self.active_doc
            or view._source_fingerprint != owner.fingerprint
        ):

            view.invalidate_document(
                self.active_doc
            )

        view.ensure_loaded()

        if view.canvas.event_map is not None:

            zoom, start, vertical = navigation

            view.canvas.set_zoom(zoom)
            view.canvas.set_start_tick(start)

            # Tempo modification does not move or insert
            # an event. Confirm its identity nonetheless.

            try:

                updated = view.canvas.event_map.event(
                    identity
                )

            except KeyError:

                updated = None

            if (
                updated is not None
                and updated.family == "tempo"
                and updated.tick == target.tick
                and updated.event.value("tempo")
                    == plan.new_tempo
            ):

                view._show_candidates((updated,))

                view.canvas.select_identity(
                    updated.identity
                )

            view.scroll.verticalScrollBar().setValue(
                vertical
            )

        return True

    def _insert_event_map_controller(self, request):
        return self._change_event_map_controller(request, inserting=True)

    def _delete_event_map_controller(self, request):
        return self._change_event_map_controller(request, inserting=False)

    def _change_event_map_controller(self, request, *, inserting):
        import mido
        from hashlib import sha256
        from PySide6.QtWidgets import QInputDialog
        from midi_studio.midi.inspection.controller_edit import EDITABLE_CONTROLLERS
        from midi_studio.midi.inspection.controller_delete import plan_controller_delete, apply_controller_delete
        from midi_studio.midi.inspection.controller_insert import apply_controller_insert
        from midi_studio.midi.inspection.controller_destinations import insertion_plans
        from midi_studio.midi.inspection.inventory import inspect_midi

        view = self.viewport_tabs.performance_window.event_map_view
        owner = self._working_midi
        if owner is None or not MainWindow._history_allowed(self):
            return False
        document, fingerprint = request[:2]
        revision = owner.revision

        def current():
            return (MainWindow._history_allowed(self) and owner is self._working_midi
                    and document is self.active_doc and document is view._document
                    and fingerprint == view._source_fingerprint == owner.fingerprint
                    and revision == owner.revision and view.canvas.event_map is not None
                    and sha256(owner.working_path.read_bytes()).hexdigest() == fingerprint)

        try:
            if not current():
                raise RuntimeError("Event Map source expired")
            midi = mido.MidiFile(str(owner.working_path))
            if inserting:
                route, tick = request[2:]
                from midi_studio.ui.controller_insert_dialog import request_controller_insert
                selection = request_controller_insert(
                    self, view.canvas.event_map, midi.ticks_per_beat,
                    route.channel, tick, EDITABLE_CONTROLLERS,
                )
                if selection is None or not current():
                    return False
                cc, tick, value = selection
                plans = insertion_plans(midi, channel=route.channel, midi_port=route.port,
                                        controller=cc, value=value, tick=tick)
                if len(plans) > 1:
                    tracks = [f"Track {p.track_index}: {midi.tracks[p.track_index].name}" for p in plans]
                    label, ok = QInputDialog.getItem(self, "Insert Controller", "Destination track:", tracks, 0, False)
                    if not ok:
                        return False
                    plan = plans[tracks.index(label)]
                else:
                    plan = plans[0]
                apply = apply_controller_insert
            else:
                item = request[2]
                if (view.canvas.selected_identity != item.identity
                        or view.canvas.event_map.event(item.identity) != item):
                    raise RuntimeError("Event selection expired")
                plan = plan_controller_delete(midi, item.event)
                if QMessageBox.question(self, "Delete Controller", plan.label + "?") != QMessageBox.StandardButton.Yes:
                    return False
                apply = apply_controller_delete
            if not current() or (not inserting and view.canvas.selected_identity != item.identity):
                raise RuntimeError("Event Map selection expired")
            canvas = view.canvas
            navigation = (canvas.zoom, canvas.start_tick, view.scroll.verticalScrollBar().value())
            playback_tick = self.live_player.current_tick()
            apply(midi, plan)
            expected = inspect_midi(midi)
            candidate_doc = None

            def validate(path):
                nonlocal candidate_doc
                if inspect_midi(mido.MidiFile(str(path))) != expected:
                    raise RuntimeError("Controller edit changed during serialization")
                candidate_doc = _prepare_transaction_document(path, owner, self.sf_stack)

            changed = owner.edit(lambda candidate: apply(candidate, plan), validate=validate, label=plan.label)
        except Exception as exc:
            view.status.setText(f"Controller edit rejected: {exc}")
            return False
        if not changed:
            return False
        self._tempo_pending = None
        self._contour_source = None
        MainWindow._cancel_dynamics_transaction(self)
        MainWindow._refresh_after_transaction(self, owner, candidate_doc, playback_tick, message=plan.label)
        if view._document is not self.active_doc or view._source_fingerprint != owner.fingerprint:
            view.invalidate_document(self.active_doc)
        view.ensure_loaded()
        if view.canvas.event_map is not None:
            zoom, start, vertical = navigation
            view.canvas.set_zoom(zoom)
            view.canvas.set_start_tick(start)
            view.scroll.verticalScrollBar().setValue(vertical)
        return True

    def _edit_event_map_controller(self, request):
        return MainWindow._edit_event_map_value(self, request, "control_change")

    def _edit_event_map_program(self, request):
        return MainWindow._edit_event_map_value(self, request, "program_change")

    def _edit_event_map_value(self, request, message_type):
        """Commit an exact controller or program declaration."""

        import mido

        from hashlib import sha256

        from midi_studio.midi.inspection.controller_edit import (
            plan_controller_edit,
            apply_controller_edit,
        )

        from midi_studio.midi.inspection.program_edit import (
            plan_program_edit, apply_program_edit,
        )

        is_program = message_type == "program_change"
        planner = plan_program_edit if is_program else plan_controller_edit
        applier = apply_program_edit if is_program else apply_controller_edit
        kind = "Program" if is_program else "Controller"

        view = (
            self.viewport_tabs.performance_window.event_map_view
        )

        owner = self._working_midi

        if (
            owner is None
            or not MainWindow._history_allowed(self)
        ):

            view.status.setText(
                f"{kind} editing unavailable"
            )

            return False

        try:

            document, fingerprint, item, value = request

            if (
                document is not self.active_doc
                or document is not view._document
                or fingerprint != owner.fingerprint
                or fingerprint != view._source_fingerprint
                or view.canvas.event_map is None
                or view.canvas.selected_identity
                    != item.identity
            ):

                raise RuntimeError(
                    "Event Map selection expired"
                )

            if item.event.message_type != message_type:
                raise ValueError("Incorrect event type")

            if view.canvas.event_map.event(
                item.identity
            ) != item:

                raise RuntimeError(
                    "Event Map source expired"
                )

            revision = owner.revision

            if sha256(
                owner.working_path.read_bytes()
            ).hexdigest() != fingerprint:

                raise RuntimeError(
                    "Working MIDI has changed"
                )

            midi = mido.MidiFile(
                str(owner.working_path)
            )

            plan = planner(
                midi,
                item.event,
                value,
            )

            if not plan.changed:
                return False

            if (
                owner is not self._working_midi
                or owner.revision != revision
                or owner.fingerprint != fingerprint
                or not MainWindow._history_allowed(self)
            ):

                raise RuntimeError(
                    "Working document changed"
                )

        except Exception as exc:

            view.status.setText(
                f"{kind} edit rejected: {exc}"
            )

            return False

        canvas = view.canvas

        navigation = (
            canvas.zoom,
            canvas.start_tick,
            view.scroll.verticalScrollBar().value(),
        )

        identity = item.identity

        tick = self.live_player.current_tick()

        candidate_doc = None

        def validate(candidate):
            nonlocal candidate_doc
            candidate_doc = _prepare_transaction_document(candidate, owner, self.sf_stack)

        try:

            changed = owner.edit(
                lambda candidate: applier(
                    candidate, plan
                ),
                validate=validate,
                label=plan.label,
            )

        except Exception as exc:

            view.status.setText(
                f"{kind} edit rejected: {exc}"
            )

            return False

        if not changed:
            return False

        self._tempo_pending = None
        self._contour_source = None

        MainWindow._cancel_dynamics_transaction(self)

        MainWindow._refresh_after_transaction(
            self,
            owner,
            candidate_doc,
            tick,
            message=plan.label,
        )

        if (
            view._document is not self.active_doc
            or view._source_fingerprint != owner.fingerprint
        ):

            view.invalidate_document(
                self.active_doc
            )

        view.ensure_loaded()

        if view.canvas.event_map is not None:

            zoom, start, vertical = navigation

            view.canvas.set_zoom(zoom)
            view.canvas.set_start_tick(start)

            try:

                updated = view.canvas.event_map.event(
                    identity
                )

            except KeyError:

                updated = None

            if (
                updated is not None
                and updated.family == item.family
                and updated.tick == item.tick
                and updated.event.message_type
                    == message_type
                and updated.event.channel
                    == item.event.channel
                and updated.event.midi_port
                    == item.event.midi_port
                and (
                    updated.event.value("program") == plan.new_value
                    if is_program else (
                        updated.event.value("control") == plan.controller
                        and updated.event.value("value") == plan.new_value
                    )
                )
            ):

                view._show_candidates((updated,))

                view.canvas.select_identity(
                    updated.identity
                )

            view.scroll.verticalScrollBar().setValue(
                vertical
            )

        return True

    def _apply_tempo_transaction(self):
        from midi_studio.midi.tempo_edit import (
            apply_tempo_plan,
        )

        workspace = (
            self.viewport_tabs.performance_window.workspace
        )

        pending = self._tempo_pending

        if (
            pending is None
            or not MainWindow._history_allowed(self)
        ):
            return False

        from midi_studio.midi.tempo_points import TempoPointPlan, apply_tempo_point_plan
        owner, revision, fingerprint, selection, plan, label = pending
        point_edit = isinstance(plan, TempoPointPlan)

        if (
            owner is not self._working_midi
            or owner.revision != revision
            or owner.fingerprint != fingerprint
            or (not point_edit and workspace.canvas.selection != selection)
        ):
            self._tempo_pending = None

            workspace.set_tempo_preview(
                None, "Preview expired"
            )

            return False

        tick = self.live_player.current_tick()

        candidate_doc = None

        def validate(candidate):
            nonlocal candidate_doc
            candidate_doc = _prepare_transaction_document(candidate, owner, self.sf_stack)

        try:
            changed = owner.edit(
                lambda midi: (apply_tempo_point_plan if point_edit else apply_tempo_plan)(midi, plan),
                validate=validate,
                label=label,
            )

        except Exception as exc:
            QMessageBox.warning(
                self,
                "Tempo editing",
                str(exc),
            )

            return False

        self._tempo_pending = None

        self._contour_source = None

        workspace.set_tempo_preview(
            None,
            "Applied" if changed else "No change",
        )

        if not changed:
            return False

        MainWindow._refresh_after_transaction(
            self,
            owner,
            candidate_doc,
            tick,
            message=label,
        )

        workspace.set_tempo_preview(
            None, "Applied"
        )

        return True

    def _cancel_dynamics_transaction(self):
        self._dynamics_pending = None
        self._dynamics_draw_source = None

    def _begin_dynamics_draw_transaction(self):
        self._dynamics_draw_source = None
        if MainWindow._history_allowed(self):
            owner = self._working_midi
            self._dynamics_draw_source = (owner, owner.revision, owner.fingerprint)

    def _preview_dynamics_transaction(self, request):
        import mido
        from io import BytesIO
        from midi_studio.midi.dynamics_edit import plan_dynamics
        from midi_studio.midi.tempo_edit import composition_extent
        from midi_studio.ui.dynamics_geometry import DynamicsIndex
        workspace = self.viewport_tabs.performance_window.workspace
        self._dynamics_pending = None
        selection, channels, parameter, operation, value, final = request
        whole_channel = operation == "scale_all"
        if (not MainWindow._history_allowed(self) or not channels or
            (selection is None and not whole_channel) or
            selection != workspace.canvas.selection or channels != workspace.canvas.selected_channels or
            parameter != workspace.canvas.dynamics_parameter):
            workspace.set_dynamics_preview(None, "Selection or editing state changed")
            return
        owner = self._working_midi
        try:
            midi = mido.MidiFile(str(owner.working_path))
            if operation == "contour":
                if getattr(self, "_dynamics_draw_source", None) != (owner, owner.revision, owner.fingerprint):
                    raise RuntimeError("Drawing source expired")
                self._dynamics_draw_source = None
            extent = composition_extent(midi)
            start = 0 if whole_channel else selection.start_tick
            end = extent if whole_channel else min(selection.end_tick, extent)
            mode = "scale" if whole_channel else operation
            plan = plan_dynamics(midi, parameter, channels, start, end, mode,
                value / 100 if mode == "scale" else value, final)
            if not plan.changed:
                workspace.set_dynamics_preview(None, "No change")
                return
            proposed = mido.MidiFile(file=BytesIO(plan.proposed))
            notes = []
            for track in proposed.tracks:
                tick = 0
                for msg in track:
                    tick += msg.time
                    if msg.type == "note_on" and msg.velocity > 0:
                        notes.append(dict(channel=msg.channel, start_tick=tick, velocity=msg.velocity))
            index = DynamicsIndex(notes, proposed)
        except Exception as exc:
            workspace.set_dynamics_preview(None, str(exc))
            return
        label = (f"Scale Whole Channel {parameter.title()} ({value:g}%)"
                 if whole_channel else f"{operation.title()} {parameter.title()}")
        self._dynamics_pending = (owner, owner.revision, owner.fingerprint, selection, channels, parameter, plan, label)
        workspace.set_dynamics_preview((channels, index), "Gold: proposed")

    def _load_dynamics_points(self):
        import mido
        from midi_studio.midi.dynamics_edit import dynamics_points
        workspace = self.viewport_tabs.performance_window.workspace
        self._dp_source = None
        if not MainWindow._history_allowed(self):
            return
        owner = self._working_midi
        try:
            midi = mido.MidiFile(str(owner.working_path))
            parameter = workspace.canvas.dynamics_parameter
            token = object()
            self._dp_source = (token,owner,owner.revision,owner.fingerprint,parameter,midi)
            workspace.canvas.set_dynamics_points(dynamics_points(midi,parameter),token)
            workspace.dynamics_status.setText("Select dynamics point")
        except Exception as exc:
            workspace.dynamics_status.setText(str(exc))

    def _edit_dynamics_point(self, request):
        from midi_studio.midi.dynamics_edit import plan_dynamics_point
        workspace = self.viewport_tabs.performance_window.workspace
        token,operation,channel,target,tick,value = request
        self._dynamics_pending = None
        source = getattr(self,"_dp_source",None)
        if source is None or not MainWindow._history_allowed(self):
            return False
        saved,owner,revision,fingerprint,parameter,midi = source
        if (token is not saved or owner is not self._working_midi or owner.revision != revision
                or owner.fingerprint != fingerprint or parameter != workspace.canvas.dynamics_parameter
                or not workspace.canvas._dp_mode):
            workspace.dynamics_status.setText("Point source expired")
            return False
        try:
            plan = plan_dynamics_point(midi,parameter,channel,operation,target,tick,value)
        except Exception as exc:
            workspace.dynamics_status.setText(str(exc)); return False
        if not plan.changed:
            return False
        self._dynamics_pending = (owner,revision,fingerprint,workspace.canvas.selection,workspace.canvas.selected_channels,parameter,plan,f"{operation.title()} {parameter.title()} Point")
        return MainWindow._apply_dynamics_transaction(self)

    def _apply_dynamics_transaction(self):
        from midi_studio.midi.dynamics_edit import apply_dynamics_plan
        workspace = self.viewport_tabs.performance_window.workspace
        pending = self._dynamics_pending
        if pending is None or not MainWindow._history_allowed(self):
            return False
        owner, revision, fingerprint, selection, channels, parameter, plan, label = pending
        if (owner is not self._working_midi or owner.revision != revision or owner.fingerprint != fingerprint
            or selection != workspace.canvas.selection or channels != workspace.canvas.selected_channels
            or parameter != workspace.canvas.dynamics_parameter):
            self._dynamics_pending = None
            workspace.set_dynamics_preview(None, "Preview expired")
            return False
        tick = self.live_player.current_tick()
        candidate_doc = None
        def validate(candidate):
            nonlocal candidate_doc
            candidate_doc = _prepare_transaction_document(candidate, owner, self.sf_stack)
        try:
            changed = owner.edit(lambda midi: apply_dynamics_plan(midi, plan), validate=validate, label=label)
        except Exception as exc:
            workspace.set_dynamics_preview(None, str(exc))
            self._dynamics_pending = None
            return False
        self._dynamics_pending = None
        workspace.set_dynamics_preview(None, "Applied" if changed else "No change")
        if changed:
            MainWindow._refresh_after_transaction(self, owner, candidate_doc, tick, message=label)
            workspace.set_dynamics_preview(None, "Applied")
        return changed

    def _undo_transaction(self):
        return MainWindow._apply_history_transaction(
            self, undo=True
        )

    def _redo_transaction(self):
        return MainWindow._apply_history_transaction(
            self, undo=False
        )

    def _apply_history_transaction(self, *, undo):
        """Restore one shared document revision."""

        if not MainWindow._history_allowed(self):
            return False

        owner = self._working_midi

        if owner is None:
            return False

        if undo:
            if not owner.can_undo:
                return False

            operation = owner.undo
            label = owner.undo_label
            title = "Undo"

        else:
            if not owner.can_redo:
                return False

            operation = owner.redo
            label = owner.redo_label
            title = "Redo"

        tick = self.live_player.current_tick()

        candidate_doc = None

        def validate(candidate):
            nonlocal candidate_doc
            candidate_doc = _prepare_transaction_document(candidate, owner, self.sf_stack)

        try:
            changed = operation(
                validate=validate
            )

        except Exception as exc:
            QMessageBox.warning(
                self, title, str(exc)
            )

            return False

        if not changed:
            return False

        MainWindow._refresh_after_transaction(
            self,
            owner,
            candidate_doc,
            tick,
            message=f"{title}: {label}",
        )

        return True

    def _metadata_allowed(self) -> bool:
        return (self._patch_allowed()
                and self.active_doc.raw_midi.type in (0, 1)
                and bool(self.active_doc.raw_midi.tracks))

    def _edit_metadata(self) -> None:
        if not self._metadata_allowed():
            return
        owner = self._working_midi
        revision = owner.revision
        dialog = MetadataDialog(read_metadata(self.active_doc.raw_midi), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if (not self._metadata_allowed() or self._working_midi is not owner
                or owner.revision != revision):
            return
        self._apply_metadata(dialog.changes())

    def _refresh_after_transaction(
        self, owner, doc, tick,
        *,
        show_analysis=False,
        message=None,
    ) -> None:
        """Refresh application state after a committed MIDI change.

        The candidate has already been parsed and validated.
        WorkingMidi remains the authoritative document owner.

        Preserve musical position rather than elapsed seconds.
        Analytical evidence from the previous revision must
        not be presented as evidence for the new revision.
        """

        MainWindow._invalidate_musical_chat(self)
        was_paused = (
            self.live_player.is_paused is True
        )

        self.active_doc = doc

        doc.filepath = owner.working_path
        doc.display_path = owner.source_path

        doc.prepared_analysis = None

        self._acoustic_diagnostics = []

        self.batch_runner.set_active_document(doc)

        self.setWindowTitle(
            f"MIDI Studio — {owner.source_path.name}"
            + (" *" if owner.dirty or MainWindow._patch_dirty(self) else "")
        )

        playback_ready = self._prepare_live_playback(doc)

        if not playback_ready:
            apply_soundfont_stack(
                doc, SoundFontStack()
            )

        doc.brief_text = to_brief(doc)

        if isinstance(
            self.viewport_tabs, TabbedViewport3D
        ):
            self.viewport_tabs.refresh_document(doc)
        else:
            self.viewport_tabs.set_document(doc)
        self.channel_panel.set_document(doc)
        self.analysis_panel.set_document(doc)

        if show_analysis:
            self.tabs.setCurrentWidget(
                self.analysis_panel
            )

        self._refresh_diagnostics()

        sec = tick_to_seconds(
            tick,
            doc.tempo_map,
            doc.ticks_per_beat,
        )

        self._seek_playback(
            min(
                doc.duration_seconds,
                max(0.0, sec),
            )
        )

        if was_paused and playback_ready:
            restored = (
                self.live_player.restore_paused_position(
                    self.live_player.current_tick()
                )
            )

            if not restored:
                self.log.appendPlainText(
                    "Paused playback state could not "
                    "be restored. Playback remains stopped."
                )

        self._update_patch_controls()

        if message:
            self.log.appendPlainText(message)

        if getattr(self, "_melodic_timer", None) is not None:
            MainWindow._request_melodic_edit(self, owner)

    def _apply_metadata(self, changes) -> None:
        if not self._metadata_allowed():
            return
        owner = self._working_midi
        current = read_metadata(self.active_doc.raw_midi)
        if not changes or all(getattr(current, key, None) == value
                              for key, value in changes.items()):
            return
        tick = self.live_player.current_tick()
        candidate_doc = None

        def validate(candidate):
            nonlocal candidate_doc
            candidate_doc = analyze_midi(candidate, sf_stack=self.sf_stack)
            actual = read_metadata(candidate_doc.raw_midi)
            for key, value in changes.items():
                if getattr(actual, key) != value:
                    raise ValueError(f"Metadata read-back mismatch: {key}")
            candidate_doc.filepath = owner.working_path
            candidate_doc.display_path = owner.source_path
            candidate_doc.prepared_analysis = None
            candidate_doc.brief_text = to_brief(candidate_doc)

        try:
            changed = owner.edit(
                lambda midi: update_metadata(
                    midi, changes
                ),
                validate=validate,
                label="Edit Composition Metadata",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Metadata change", str(exc))
            return
        if not changed:
            return
        MainWindow._refresh_after_transaction(
            self,
            owner,
            candidate_doc,
            tick,
            show_analysis=True,
            message=(
                "Metadata updated: "
                + ", ".join(sorted(changes))
                + f" (working revision {owner.revision})"
            ),
        )

    def _patch_dirty(self):
        return (getattr(self, "_patch_assignments", PatchAssignments()) !=
                getattr(self, "_saved_patch_assignments", PatchAssignments()))

    def _restore_patch_labels(self):
        from midi_studio.audio.sf_inspect import inspect_bank
        self._patch_labels = {}
        cache = {}
        for a in self._patch_assignments.entries:
            if a.soundfont not in cache:
                try:
                    cache[a.soundfont] = inspect_bank(a.soundfont)
                except Exception:
                    cache[a.soundfont] = []
            name = next((p.name for p in cache[a.soundfont]
                         if p.bank == a.bank and p.program == a.program),
                        f"Bank {a.bank}, Program {a.program}")
            self._patch_labels[a.channel] = (name, f"{name}\n{a.soundfont}\nBank {a.bank}, Program {a.program}")
        self.channel_panel.set_patch_labels(self._patch_labels)

    def _save_midi_as(self) -> bool:
        if not self._patch_allowed():
            return False
        owner = self._working_midi
        revision = owner.revision
        path, _ = QFileDialog.getSaveFileName(
            self, "Save MIDI As", str(owner.source_path),
            "MIDI (*.mid *.midi *.kar);;All files (*)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path or not self._patch_allowed():
            return False
        if self._working_midi is not owner or owner.revision != revision:
            return False
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(".mid")
        return self._save_midi(target)

    def _save_midi(self, destination=None) -> bool:
        if not self._patch_allowed():
            return False
        owner = self._working_midi
        try:
            plan = owner.plan_save(destination)
            patch_dirty = MainWindow._patch_dirty(self)
            if (plan.target == owner.source_path and not owner.dirty
                    and not plan.externally_changed):
                if patch_dirty:
                    save_assignments(owner.source_path, self._patch_assignments)
                    self._saved_patch_assignments = self._patch_assignments
                    self.setWindowTitle(f"MIDI Studio — {owner.source_path.name}")
                return True
            if plan.target != owner.source_path and patch_path(plan.target).exists():
                answer = QMessageBox.question(self, "Replace patch configuration",
                    f"Replace the saved patch configuration for {plan.target.name}?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel)
                if answer != QMessageBox.StandardButton.Yes:
                    return False
            if plan.requires_overwrite or plan.externally_changed:
                warning = ("The destination has changed externally.\n\n"
                           if plan.externally_changed else "")
                action = ("Replace this file with the current composition?"
                          if plan.requires_overwrite else
                          "Recreate the missing file from the current composition?")
                answer = QMessageBox.question(
                    self, "Confirm file replacement",
                    warning + str(plan.target) + "\n\n" + action,
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return False
            if not self._patch_allowed() or self._working_midi is not owner:
                return False
            owner.save(plan, overwrite=plan.requires_overwrite)
        except Exception as exc:
            QMessageBox.warning(self, "Save MIDI", str(exc))
            return False
        doc = self.active_doc
        doc.display_path = owner.source_path
        doc.brief_text = to_brief(doc)
        self.batch_runner.active_source_path = owner.source_path
        self.setWindowTitle(f"MIDI Studio — {owner.source_path.name}")
        self.analysis_panel.set_document(doc)
        self._remember_midi(owner.source_path)
        self.log.appendPlainText(f"Saved MIDI: {owner.source_path}")
        try:
            assignments = getattr(self, "_patch_assignments", PatchAssignments())
            save_assignments(owner.source_path, assignments)
            self._saved_patch_assignments = assignments
        except Exception as exc:
            # MIDI was already saved; retain a dirty patch state for retry.
            self._saved_patch_assignments = None
            self.setWindowTitle(f"MIDI Studio — {owner.source_path.name} *")
            QMessageBox.warning(self, "Partial save", f"MIDI saved, but patch configuration was not saved:\n{exc}")
            return False
        return True

    def _revert_midi(self) -> bool:
        if not self._patch_allowed():
            return False
        owner = self._working_midi
        if (
            not owner.dirty
            and not MainWindow._patch_dirty(self)
            and not owner.can_undo
            and not owner.can_redo
        ):
            return True

        revision = owner.revision

        prompt = (
            "Discard unsaved changes, restore the last saved "
            "composition, and clear editing history?"
            if owner.dirty or MainWindow._patch_dirty(self)
            else "Clear the retained editing history?"
        )

        answer = QMessageBox.question(
            self, "Revert to Saved",
            prompt,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if (answer != QMessageBox.StandardButton.Yes or not self._patch_allowed()
                or self._working_midi is not owner or owner.revision != revision):
            return False
        tick = self.live_player.current_tick()
        candidate_doc = None

        def validate(candidate):
            nonlocal candidate_doc
            candidate_doc = _prepare_transaction_document(candidate, owner, self.sf_stack)

        try:
            restored_patches = load_assignments(owner.source_path)
            changed = owner.revert(validate=validate)
        except Exception as exc:
            QMessageBox.warning(self, "Revert to Saved", str(exc))
            return False
        patch_changed = restored_patches != getattr(self, "_patch_assignments", PatchAssignments())
        self._patch_assignments = restored_patches
        self._saved_patch_assignments = restored_patches
        if patch_changed:
            MainWindow._restore_patch_labels(self)
        if not changed:
            if patch_changed:
                self._prepare_live_playback(self.active_doc)
                self.channel_panel.set_document(self.active_doc)
                self.setWindowTitle(f"MIDI Studio — {owner.source_path.name}")
            self._update_patch_controls()
            return True

        MainWindow._refresh_after_transaction(
            self,
            owner,
            candidate_doc,
            tick,
            message=(
                f"Restored saved MIDI: {owner.source_path}"
            ),
        )
        return True

    def _confirm_discard_edits(self) -> bool:
        owner = self._working_midi
        if owner is None or (not owner.dirty and not MainWindow._patch_dirty(self)):
            return True
        revision = owner.revision
        answer = QMessageBox.question(
            self, "Unsaved MIDI changes",
            f"Save changes to {owner.source_path.name} before continuing?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if self._working_midi is not owner or owner.revision != revision:
            return False
        if answer == QMessageBox.StandardButton.Discard:
            return True
        if answer != QMessageBox.StandardButton.Save:
            return False
        if self.live_player.is_playing or self.live_player.is_paused:
            self._stop_playback()
        return bool(self._save_midi() and self._working_midi is owner
                    and not owner.dirty and not MainWindow._patch_dirty(self))

    @Slot(int)
    def _edit_initial_effects(self, channel: int) -> bool:
        import mido
        from hashlib import sha256
        from midi_studio.midi.inspection.controller_route import unique_channel_route
        from midi_studio.midi.inspection.controller_configuration import (
            read_initial_effects, configure_initial_effects,
        )
        from midi_studio.ui.initial_effects_dialog import InitialEffectsDialog

        if not self._patch_allowed() or channel not in self.active_doc.channels:
            return False
        owner = self._working_midi
        revision, fingerprint = owner.revision, owner.fingerprint
        document = self.active_doc
        candidate_doc = None

        def current():
            return (self._patch_allowed() and self._working_midi is owner
                    and self.active_doc is document and owner.revision == revision
                    and owner.fingerprint == fingerprint
                    and sha256(owner.working_path.read_bytes()).hexdigest() == fingerprint)

        def validate(candidate):
            nonlocal candidate_doc
            candidate_doc = _prepare_transaction_document(candidate, owner, self.sf_stack)

        try:
            if not current():
                raise RuntimeError("Working MIDI has changed")
            route = unique_channel_route(mido.MidiFile(str(owner.working_path)), channel)
            initial = read_initial_effects(owner, **route)
            dialog = InitialEffectsDialog(channel, initial, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return False
            changes = dialog.changes()
            if not changes:
                return False
            if not current():
                raise RuntimeError("Channel selection expired")
            tick = self.live_player.current_tick()
            changed = configure_initial_effects(owner, **route, **changes, validate=validate)
        except Exception as exc:
            QMessageBox.warning(self, "Initial MIDI effects", str(exc))
            return False
        if changed:
            MainWindow._refresh_after_transaction(
                self, owner, candidate_doc, tick, message="Initial Reverb / Chorus")
        return changed

    @Slot(int)
    def _assign_soundfont_patch(self, channel: int) -> None:
        if not self._patch_allowed() or channel not in self.active_doc.channels:
            return
        owner = self._working_midi
        previous = self._patch_assignments
        dialog = PatchDialog(
            channel, self.render_tabs.soundfont_library,
            previous.get(channel), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if not self._patch_allowed() or self._working_midi is not owner:
            return
        selected = dialog.assignment()
        candidate = (previous.clear(channel) if selected is None
                     else previous.assign(selected))
        if candidate == previous:
            return
        tick = self.live_player.current_tick()
        self._patch_assignments = candidate
        if not self._prepare_live_playback(self.active_doc):
            self._patch_assignments = previous
            restored = self._prepare_live_playback(self.active_doc)
            if restored:
                self._seek_playback(min(self.active_doc.duration_seconds,
                    max(0.0, tick_to_seconds(tick, self.active_doc.tempo_map,
                                             self.active_doc.ticks_per_beat))))
            QMessageBox.warning(self, "Assign Patch",
                "Patch could not be loaded. Previous assignment retained."
                if restored else "Patch could not be loaded; previous playback could not be restored. See Log.")
            self._update_patch_controls()
            return
        if selected is None:
            self._patch_labels.pop(channel, None)
        else:
            name = dialog.instrument.currentText().split(" — ", 1)[-1]
            self._patch_labels[channel] = (name,
                f"{name}\n{selected.soundfont}\nBank {selected.bank}, Program {selected.program}")
        self.channel_panel.set_patch_labels(self._patch_labels)
        self.channel_panel.set_document(self.active_doc)
        self.setWindowTitle(f"MIDI Studio — {owner.source_path.name}"
                            + (" *" if owner.dirty or MainWindow._patch_dirty(self) else ""))
        self._seek_playback(min(self.active_doc.duration_seconds,
            max(0.0, tick_to_seconds(tick, self.active_doc.tempo_map,
                                     self.active_doc.ticks_per_beat))))
        self._update_patch_controls()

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
            candidate_doc.display_path = owner.source_path
            candidate_doc.brief_text = to_brief(candidate_doc)

        try:
            changed = owner.edit(
                lambda midi: substitute_program(midi, channel, program),
                validate=validate,
                label="Change Instrument",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Instrument change", str(exc))
            return
        if not changed:
            return

        MainWindow._refresh_after_transaction(
            self,
            owner,
            candidate_doc,
            tick,
        )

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

    def _on_performance_gain_changed(self, gain: float) -> None:
        # Update the authoritative transport and its mirror
        # without re-emitting another user gain request.
        self.transport.set_gain(gain)
        self._on_transport_gain_changed(gain)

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

    def _update_analysis_menu(self):
        ready = self.active_doc is not None and self._load_thread is None
        self.summary_act.setEnabled(ready)
        self.musical_chat_act.setEnabled(ready and self._working_midi is not None)
        self.detail_act.setEnabled(ready)
        self.inspection_act.setEnabled(ready)
        self.rerun_act.setEnabled(self._patch_allowed())

    def _invalidate_musical_chat(self):
        dialog = getattr(self, "_musical_chat_dialog", None)
        if dialog is not None:
            dialog.invalidate()
            dialog.close()

    def show_musical_chat(self):
        owner = self._working_midi
        if owner is None or self._load_thread is not None or self.active_doc is None:
            return
        dialog = getattr(self, "_musical_chat_dialog", None)
        if dialog is not None:
            if dialog._worker is not None or (dialog._valid and dialog.isVisible()):
                dialog.show()
                dialog.raise_()
                dialog.activateWindow()
                return
            dialog.deleteLater()
            self._musical_chat_dialog = None
        try:
            from midi_studio.inquiry.document import capture, DocumentSession
            from midi_studio.ui.musical_chat import MusicalChatDialog
            data, revision = capture(owner)
            binding = getattr(self, "_melodic_binding", None)
            snapshot = binding.current if binding is not None and binding.document is owner else None
            dialog = MusicalChatDialog(lambda: DocumentSession(data, revision, melodic_snapshot=snapshot),
                                       revision, owner.source_path.name, self)
            self._musical_chat_dialog = dialog
            dialog.show()
        except Exception:
            QMessageBox.warning(self, "Musical Chat", "Unable to prepare the working composition.")

    def _rerun_analysis(self):
        if not self._patch_allowed():
            return
        owner = self._working_midi
        doc = self.active_doc
        revision = owner.revision
        if QMessageBox.question(self, "Re-run Analysis", "Regenerate deterministic analysis? This may take some time.",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
            return
        if not self._patch_allowed() or self._working_midi is not owner or owner.revision != revision:
            return
        dialog = None
        try:
            dialog = AnalysisContextDialog(owner.working_path, parent=self, mode="rerun")
            dialog.exec()
            if (dialog.worker.error is None and dialog.worker.refreshed is not None and self.active_doc is doc
                    and self._working_midi is owner and owner.revision == revision):
                doc.prepared_analysis = dialog.worker.refreshed
                self.analysis_panel.set_document(doc)
                self.viewport_tabs.refresh_harmony_annotations()
                self.log.appendPlainText("Deterministic analysis refreshed.")
        except Exception as exc:
            QMessageBox.warning(self, "Re-run Analysis", str(exc))
        finally:
            if dialog is not None:
                dialog.deleteLater()

    def show_analysis_context(self, mode="review") -> None:
        if isinstance(mode, bool):
            mode = "review"
        if self.active_doc is None:
            return

        if self._load_thread is not None:
            return

        # A review is a consumer of prepared evidence, never a request
        # to perform deterministic analysis implicitly.
        prepared = self.active_doc.prepared_analysis
        if prepared is None and mode != "inspection":
            QMessageBox.information(
                self, "Analysis Context",
                "Prepared analysis is unavailable for this revision. "
                "Choose Re-run Analysis while playback is stopped.",
            )
            return

        # Use the successfully loaded document, rather
        # than the path of a potentially failed load.
        path = Path(self.active_doc.filepath)

        try:
            dialog = AnalysisContextDialog(
                path, parent=self,
                prepared=prepared, **({"mode": mode} if mode != "review" else {}),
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
        default_name = f"{getattr(self.active_doc, 'display_path', self.active_doc.filepath).stem}_brief.txt"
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
        from midi_studio.ui.audio_effects import load_config
        try:
            opts.effects = load_config(self.settings)
            opts.effects.resolved(synth.sample_rate)
        except Exception as exc:
            QMessageBox.warning(self, "MIDI Studio", f"Invalid audio effects: {exc}")
            return None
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

        assignments = getattr(self, "_patch_assignments", PatchAssignments())
        if assignments.entries and self._working_midi is not None:
            active = str(Path(self._working_midi.working_path).resolve())
            if any(str(Path(m).resolve()) == active for m in midis):
                opts.patch_assignments = {active: assignments}
                opts.patch_soundfonts = tuple(self.render_tabs.playback_soundfont_paths())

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

        dialog = getattr(self, "_musical_chat_dialog", None)
        if dialog is not None and dialog._worker is not None:
            MainWindow._invalidate_musical_chat(self)
            self.log.appendPlainText("Musical Chat is finishing its inquiry. Close again when it finishes.")
            event.ignore()
            return
        MainWindow._invalidate_musical_chat(self)
        self._stop_melodic_preparation()
        self.viewport_tabs.performance_window.close()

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
