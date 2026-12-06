"""Read-only, visible-only synthesis diagnostics."""
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton
from midi_studio.playback.fluid_capabilities import discover

class FluidDiagnosticsDialog(QDialog):
    def __init__(self, player, parent=None):
        super().__init__(parent)
        self.player = player
        self.setWindowTitle("FluidSynth Diagnostics")
        self.resize(460, 280)
        self.peak = None
        layout = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        reset = QPushButton("Reset sampled peak")
        reset.clicked.connect(self.reset_peak)
        layout.addWidget(reset)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        layout.addWidget(close)
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.refresh)
        self.version = discover(player._lib).version

    def reset_peak(self):
        self.peak = None
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def refresh(self):
        try:
            s = self.player.diagnostics_snapshot()
            voices = s["voices"]
            if voices is not None:
                self.peak = max(voices, self.peak if self.peak is not None else 0)
            def fmt(value, spec=""):
                return "Unavailable" if value is None else format(value, spec)
            lines = ["Library: " + (self.version or "Unavailable"),
                     "Synthesizer: " + ("Ready" if s["active"] else "Not initialized"),
                     "Configured driver: " + (s["driver"] or "Default / unknown"),
                     "Audio driver active: " + str(s["driver_active"]),
                     "Configured sample rate: " + fmt(s["sample_rate"]),
                     "Synthesis CPU load (%): " + fmt(s["cpu_load"], ".1f"),
                     "Voices: " + fmt(voices) + " / " + fmt(s["polyphony"]),
                     "Sampled peak since reset: " + fmt(self.peak),
                     "Gain: " + fmt(s["gain"], ".3f"), "SoundFonts:"]
            lines.extend(f"  {path} (ID {sfid})" for path, sfid in s["soundfonts"])
            self.info.setText("\n".join(lines))
        except Exception as exc:
            self.info.setText(f"Diagnostics unavailable: {exc}")
