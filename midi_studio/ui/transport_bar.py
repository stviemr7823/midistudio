"""Playback transport, position indicators and master gain."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
)


def _fmt_time(seconds: float) -> str:
    total = max(0, int(seconds))
    mins, secs = divmod(total, 60)
    return f"{mins:02d}:{secs:02d}"


class TransportBar(QFrame):
    """Middle-zone playback transport and camera mode bar."""

    play_pause_clicked = Signal()
    stop_clicked = Signal()
    seek_requested = Signal(float)        # target time in seconds
    camera_mode_changed = Signal(str)
    gain_changed = Signal(float)

    enabled_state_changed = Signal(bool)
    duration_changed = Signal(float)
    playing_state_changed = Signal(bool)
    position_changed = Signal(float, int, int)
    gain_state_changed = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)

        self._duration_sec: float = 0.0
        self._scrubbing: bool = False
        self._playing_state = False
        self._position_state = (0.0, 1, 1)

        self.play_btn = QPushButton("Play")
        self.stop_btn = QPushButton("Stop")

        button_width = max(
            68,
            self.play_btn.fontMetrics().horizontalAdvance(
                "Pause"
            ) + 28,
            self.stop_btn.fontMetrics().horizontalAdvance(
                "Stop"
            ) + 28,
        )

        self.play_btn.setFixedWidth(button_width)
        self.stop_btn.setFixedWidth(button_width)

        self.scrubber = QSlider(Qt.Orientation.Horizontal)
        self.scrubber.setRange(0, 1000)

        self.time_lbl = QLabel("00:00 / 00:00")
        self.time_lbl.setStyleSheet("font-family: monospace;")
        self.bar_lbl = QLabel("Bar 1:1")
        self.bar_lbl.setStyleSheet("font-family: monospace;")
        self.time_lbl.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.time_lbl.ensurePolished()
        self.time_lbl.setMinimumWidth(
            self.time_lbl.fontMetrics().horizontalAdvance(
                "000:00 / 000:00"
            ) + 8
        )

        self.bar_lbl.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.bar_lbl.ensurePolished()
        self.bar_lbl.setMinimumWidth(
            self.bar_lbl.fontMetrics().horizontalAdvance(
                "Bar 0000:00"
            ) + 8
        )

        self.cam_combo = QComboBox()
        self.cam_combo.addItems(["Top-Down Orbit", "Static Top-Down", "Free Camera"])
        self.cam_combo.setEnabled(False)  # enabled in Phase 4


        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 5, 8, 5)
        lay.setSpacing(8)
        lay.addWidget(self.play_btn)
        lay.addWidget(self.stop_btn)
        lay.addWidget(self.scrubber, 1)
        lay.addWidget(self.time_lbl)
        lay.addWidget(self.bar_lbl)

        self.play_btn.clicked.connect(self.play_pause_clicked.emit)
        self.stop_btn.clicked.connect(self.stop_clicked.emit)
        self.cam_combo.currentTextChanged.connect(self.camera_mode_changed.emit)

        self.scrubber.sliderPressed.connect(self._on_press)
        self.scrubber.sliderReleased.connect(self._on_release)
        self.scrubber.sliderMoved.connect(self._on_moved)

        self.set_enabled_state(False)

        self.gain_lbl = QLabel("Gain 0.20")
        self.gain_lbl.setStyleSheet("font-family: monospace;")
        self.gain_lbl.ensurePolished()
        self.gain_lbl.setMinimumWidth(
            self.gain_lbl.fontMetrics().horizontalAdvance(
                "Gain 2.00"
            ) + 4
        )
        self.gain_slider = QSlider(Qt.Orientation.Horizontal)
        self.gain_slider.setRange(0, 200)  # 0.00 to 2.00 in 0.01 steps
        self.gain_slider.setValue(20)
        self.gain_slider.setFixedWidth(96)
        self.gain_slider.setToolTip("Master synthesis gain (0.00 – 2.00)")

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.VLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)

        lay.addWidget(separator)
        lay.addWidget(self.gain_lbl)
        lay.addWidget(self.gain_slider)
        self.gain_slider.valueChanged.connect(self._on_gain_slider_changed)

    def set_enabled_state(self, enabled: bool) -> None:
        self.play_btn.setEnabled(enabled)
        self.stop_btn.setEnabled(enabled)
        self.scrubber.setEnabled(enabled)
        self.enabled_state_changed.emit(enabled)

    def set_duration(self, duration_sec: float) -> None:
        self._duration_sec = max(0.0, duration_sec)
        self.duration_changed.emit(self._duration_sec)
        self.set_position(0.0, 1, 1)

    def set_playing(self, playing: bool) -> None:
        self._playing_state = bool(playing)
        self.play_btn.setText("Pause" if playing else "Play")
        self.playing_state_changed.emit(self._playing_state)

    def set_position(self, current_sec: float, bar: int, beat: int) -> None:
        self._position_state = (
            float(current_sec), int(bar), int(beat)
        )
        self.time_lbl.setText(f"{_fmt_time(current_sec)} / {_fmt_time(self._duration_sec)}")
        self.bar_lbl.setText(f"Bar {bar}:{beat}")
        if not self._scrubbing and self._duration_sec > 0.0:
            ratio = max(0.0, min(1.0, current_sec / self._duration_sec))
            self.scrubber.blockSignals(True)
            self.scrubber.setValue(int(round(ratio * 1000)))
            self.scrubber.blockSignals(False)

        elif not self._scrubbing:
            self.scrubber.setValue(0)

        self.position_changed.emit(
            *self._position_state
        )

    def _on_press(self) -> None:
        self._scrubbing = True

    def _on_moved(self, value: int) -> None:
        sec = (value / 1000.0) * self._duration_sec
        self.time_lbl.setText(f"{_fmt_time(sec)} / {_fmt_time(self._duration_sec)}")

    def _on_release(self) -> None:
        self._scrubbing = False
        sec = (self.scrubber.value() / 1000.0) * self._duration_sec
        self.seek_requested.emit(sec)

    def set_gain(self, gain: float) -> None:
        clamped = max(0.0, min(2.0, float(gain)))
        self.gain_slider.blockSignals(True)
        self.gain_slider.setValue(int(round(clamped * 100)))
        self.gain_slider.blockSignals(False)
        self.gain_lbl.setText(f"Gain {clamped:.2f}")
        self.gain_state_changed.emit(clamped)

    def _on_gain_slider_changed(self, value: int) -> None:
        gain = value / 100.0
        self.gain_lbl.setText(f"Gain {gain:.2f}")
        self.gain_changed.emit(gain)
        self.gain_state_changed.emit(gain)

    def mirror_state_to(self, target):
        """Synchronize a secondary transport presentation.

        Connections are one-way. User requests from the
        secondary bar are wired separately by MainWindow.
        """

        if target is self:
            raise ValueError("Cannot mirror transport to itself")

        self.enabled_state_changed.connect(
            target.set_enabled_state
        )

        self.duration_changed.connect(
            target.set_duration
        )

        self.playing_state_changed.connect(
            target.set_playing
        )

        self.position_changed.connect(
            target.set_position
        )

        self.gain_state_changed.connect(
            target.set_gain
        )

        # Initialize the target from current state.
        target.set_enabled_state(
            self.play_btn.isEnabled()
        )

        target.set_duration(self._duration_sec)

        target.set_playing(self._playing_state)

        target.set_position(*self._position_state)

        target.set_gain(
            self.gain_slider.value() / 100.0
        )
