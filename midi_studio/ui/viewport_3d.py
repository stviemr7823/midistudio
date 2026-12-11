"""OpenGL 3.3 Core 3D sequence viewport with GPU-instanced note bars."""

from __future__ import annotations

import ctypes
import math
from typing import Optional

import numpy as np

from midi_studio.ui.measure_geometry import build_measure_geometry
from OpenGL.GL import (
    GL_ARRAY_BUFFER,
    GL_BLEND,
    GL_COLOR_BUFFER_BIT,
    GL_DEPTH_BUFFER_BIT,
    GL_DEPTH_TEST,
    GL_DYNAMIC_DRAW,
    GL_FALSE,
    GL_FLOAT,
    GL_LINEAR,
    GL_LINES,
    GL_ONE_MINUS_SRC_ALPHA,
    GL_RGBA,
    GL_SRC_ALPHA,
    GL_STATIC_DRAW,
    GL_TEXTURE0,
    GL_TEXTURE_2D,
    GL_TEXTURE_MAG_FILTER,
    GL_TEXTURE_MIN_FILTER,
    GL_TRIANGLES,
    GL_UNSIGNED_BYTE,
    glActiveTexture,
    glBindBuffer,
    glBindTexture,
    glBindVertexArray,
    glBlendFunc,
    glBufferData,
    glClear,
    glClearColor,
    glDeleteBuffers,
    glDeleteProgram,
    glDeleteTextures,
    glDeleteVertexArrays,
    glDepthMask,
    glDisable,
    glDrawArrays,
    glDrawArraysInstanced,
    glEnable,
    glEnableVertexAttribArray,
    glGenBuffers,
    glGenTextures,
    glGenVertexArrays,
    glGetUniformLocation,
    glLineWidth,
    glTexImage2D,
    glTexParameteri,
    glUniform1i,
    glUniformMatrix4fv,
    glUseProgram,
    glVertexAttribDivisor,
    glVertexAttribPointer,
    glViewport,
)
from OpenGL.GL.shaders import compileProgram, compileShader
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QOpenGLContext, QColor, QFont, QFontMetrics, QImage, QMouseEvent, QPainter, QWheelEvent
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from midi_studio.models import MidiDocument

# ── Shaders (OpenGL 3.3 Core) ────────────────────────────────────────────────

_BAR_VERT = """
#version 330 core
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNormal;
layout(location = 2) in vec3 aInstPos;
layout(location = 3) in vec3 aInstScale;
layout(location = 4) in vec4 aInstColor;

uniform mat4 uVP;

out vec4 vColor;
out float vShade;

void main() {
    vec3 worldPos = aPos * aInstScale + aInstPos;
    gl_Position = uVP * vec4(worldPos, 1.0);
    vColor = aInstColor;
    // Soft directional shading so 3D bars read clearly against black
    vec3 lightDir = normalize(vec3(0.35, 0.85, 0.4));
    vShade = 0.55 + 0.45 * max(dot(aNormal, lightDir), 0.0);
}
"""

_BAR_FRAG = """
#version 330 core
in vec4 vColor;
in float vShade;
out vec4 FragColor;

void main() {
    FragColor = vec4(vColor.rgb * vShade, vColor.a);
}
"""

_LINE_VERT = """
#version 330 core
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec4 aColor;

uniform mat4 uVP;
out vec4 vColor;

void main() {
    gl_Position = uVP * vec4(aPos, 1.0);
    vColor = aColor;
}
"""

_LINE_FRAG = """
#version 330 core
in vec4 vColor;
out vec4 FragColor;

void main() {
    FragColor = vColor;
}
"""

_LABEL_VERT = """
#version 330 core
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec2 aUV;

uniform mat4 uVP;
out vec2 vUV;

void main() {
    gl_Position = uVP * vec4(aPos, 1.0);
    vUV = aUV;
}
"""

_LABEL_FRAG = """
#version 330 core
in vec2 vUV;
uniform sampler2D uTex;
out vec4 FragColor;

void main() {
    vec4 texel = texture(uTex, vUV);
    if (texel.a < 0.05) discard;
    FragColor = texel;
}
"""


# ── Unit cube geometry (36 vertices: pos3 + normal3) ─────────────────────────

def _unit_cube_vertices() -> np.ndarray:
    """Unit cube centered in X/Z [-0.5, 0.5] and resting on Y [0.0, 1.0]."""
    faces = [
        # Top (+Y)
        ([(-0.5, 1, -0.5), (-0.5, 1, 0.5), (0.5, 1, 0.5),
          (-0.5, 1, -0.5), (0.5, 1, 0.5), (0.5, 1, -0.5)], (0, 1, 0)),
        # Bottom (-Y)
        ([(-0.5, 0, -0.5), (0.5, 0, 0.5), (-0.5, 0, 0.5),
          (-0.5, 0, -0.5), (0.5, 0, -0.5), (0.5, 0, 0.5)], (0, -1, 0)),
        # Front (+Z)
        ([(-0.5, 0, 0.5), (0.5, 0, 0.5), (0.5, 1, 0.5),
          (-0.5, 0, 0.5), (0.5, 1, 0.5), (-0.5, 1, 0.5)], (0, 0, 1)),
        # Back (-Z)
        ([(0.5, 0, -0.5), (-0.5, 0, -0.5), (-0.5, 1, -0.5),
          (0.5, 0, -0.5), (-0.5, 1, -0.5), (0.5, 1, -0.5)], (0, 0, -1)),
        # Right (+X)
        ([(0.5, 0, 0.5), (0.5, 0, -0.5), (0.5, 1, -0.5),
          (0.5, 0, 0.5), (0.5, 1, -0.5), (0.5, 1, 0.5)], (1, 0, 0)),
        # Left (-X)
        ([(-0.5, 0, -0.5), (-0.5, 0, 0.5), (-0.5, 1, 0.5),
          (-0.5, 0, -0.5), (-0.5, 1, 0.5), (-0.5, 1, -0.5)], (-1, 0, 0)),
    ]
    data: list[float] = []
    for verts, norm in faces:
        for v in verts:
            data.extend(v)
            data.extend(norm)
    return np.array(data, dtype=np.float32)


# ── Minimal 4x4 matrix math (column-major for OpenGL) ────────────────────────

def _perspective(fov_deg: float, aspect: float, near: float, far: float) -> np.ndarray:
    f = 1.0 / math.tan(math.radians(fov_deg) * 0.5)
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = f / max(aspect, 1e-4)
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = (2.0 * far * near) / (near - far)
    m[3, 2] = -1.0
    return m


def _look_at(eye: np.ndarray, target: np.ndarray, up: np.ndarray) -> np.ndarray:
    f = target - eye
    f = f / max(float(np.linalg.norm(f)), 1e-6)
    s = np.cross(f, up)
    s = s / max(float(np.linalg.norm(s)), 1e-6)
    u = np.cross(s, f)

    m = np.eye(4, dtype=np.float32)
    m[0, :3] = s
    m[1, :3] = u
    m[2, :3] = -f
    m[0, 3] = -float(np.dot(s, eye))
    m[1, 3] = -float(np.dot(u, eye))
    m[2, 3] = float(np.dot(f, eye))
    return m


def _velocity_color(vel: float) -> tuple[float, float, float]:
    """Velocity heat map: pp (blue/teal) -> mp-mf (emerald/cyan) -> f-ff (amber/red)."""
    if vel <= 45.0:
        t = vel / 45.0
        return (0.12 + 0.08 * t, 0.35 + 0.40 * t, 0.85 + 0.10 * t)
    if vel <= 85.0:
        t = (vel - 45.0) / 40.0
        return (0.20 + 0.15 * t, 0.75 + 0.15 * t, 0.95 - 0.55 * t)
    t = min(1.0, (vel - 85.0) / 42.0)
    return (0.95 + 0.05 * t, 0.65 - 0.45 * t, 0.18 - 0.10 * t)


# ── Viewport Widget ──────────────────────────────────────────────────────────

def _channel_layout(
    channels, spacing: float
) -> tuple[dict[int, float], float]:
    """Center occupied MIDI channels without changing their identities."""
    occupied = sorted({
        int(ch) for ch in channels
        if 0 <= int(ch) < 16
    })
    midpoint = (len(occupied) - 1) * 0.5
    positions = {
        ch: (index - midpoint) * spacing
        for index, ch in enumerate(occupied)
    }
    # Preserve perpendicular grid markers for solo and empty documents.
    half_extent = max(0.5, midpoint) * spacing
    return positions, half_extent


class SequenceViewport3D(QOpenGLWidget):
    """3D sliding-window MIDI graph rendered with OpenGL 3.3 Core instancing."""

    WINDOW_BACK_SEC = 2.0
    WINDOW_AHEAD_SEC = 10.0
    TIME_SCALE = 1.6          # world units per second along X
    LANE_SPACING = 0.95       # world units between occupied channels along Z
    MAX_BAR_HEIGHT = 3.2      # world units for velocity 127

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(480, 260)

        self._doc: Optional[MidiDocument] = None
        self._channel_positions, self._channel_half_extent = (
            _channel_layout((), self.LANE_SPACING)
        )
        self._measure_geometry = build_measure_geometry(None)
        self._start_secs: np.ndarray = np.zeros(0, dtype=np.float64)
        self._playhead_sec: float = 0.0
        self._is_playing: bool = False

        self._visible: list[bool] = [True] * 16
        self._muted: list[bool] = [False] * 16
        self._solo: list[bool] = [False] * 16

        # Camera state (spherical orbit around playhead center)
        self._camera_mode: str = "Top-Down Orbit"
        self._yaw_deg: float = -12.0
        self._pitch_deg: float = 66.0
        self._distance: float = 15.0
        self._last_mouse: Optional[QPointF] = None

        # OpenGL handles
        self._bar_prog: int = 0
        self._line_prog: int = 0
        self._bar_vao: int = 0
        self._cube_vbo: int = 0
        self._inst_vbo: int = 0
        self._line_vao: int = 0
        self._line_vbo: int = 0
        self._gl_ready: bool = False

        # Maps channel (0..15, or -1 for global) -> list of (bar_start, bar_end, severity)
        self._diag_spans: dict[int, list[tuple[int, int, str]]] = {}
        self._label_prog: int = 0
        self._label_vao: int = 0
        self._label_vbo: int = 0
        self._label_tex_cache: dict[int, tuple[int, float, float]] = {}
        self._retired_label_textures: list[int] = []
        self._resource_context = None

    # ── Public API ────────────────────────────────────────────────────────────

    def set_document(self, doc: Optional[MidiDocument]) -> None:
        self._doc = doc
        channels = (
            doc.notes["channel"]
            if doc is not None and len(doc.notes)
            else ()
        )
        self._channel_positions, self._channel_half_extent = (
            _channel_layout(channels, self.LANE_SPACING)
        )
        self._measure_geometry = build_measure_geometry(doc)
        self._start_secs = doc.notes["start_sec"] if doc is not None and len(doc.notes) else np.zeros(0, dtype=np.float64)
        self._playhead_sec = 0.0
        self._diag_spans = {}
        self._clear_label_cache()
        self.update()

    def set_diagnostics(self, diagnostics: list) -> None:
        spans: dict[int, list[tuple[int, int, str]]] = {}
        for d in diagnostics:
            if d.severity in ("error", "warning"):
                spans.setdefault(int(d.channel), []).append(
                    (int(d.bar_start), int(d.bar_end), str(d.severity))
                )
        self._diag_spans = spans
        self.update()

    def _note_diagnostic_severity(self, ch: int, bar_1: int) -> Optional[str]:
        best: Optional[str] = None
        for bucket in (ch, -1):
            for b_start, b_end, sev in self._diag_spans.get(bucket, ()):
                if b_start <= bar_1 <= b_end:
                    if sev == "error":
                        return "error"
                    best = "warning"
        return best

    def set_playhead(self, sec: float, playing: bool = False) -> None:
        self._playhead_sec = max(0.0, sec)
        self._is_playing = playing
        if playing and self._camera_mode == "Top-Down Orbit":
            self._yaw_deg = (self._yaw_deg + 0.12) % 360.0
        self.update()

    def set_channel_mix(self, visible: list[bool], muted: list[bool], solo: list[bool]) -> None:
        self._visible = list(visible[:16])
        self._muted = list(muted[:16])
        self._solo = list(solo[:16])
        self.update()

    def set_camera_mode(self, mode: str) -> None:
        self._camera_mode = mode
        if mode == "Static Top-Down":
            self._yaw_deg = 0.0
            self._pitch_deg = 72.0
        elif mode == "Top-Down Orbit":
            self._pitch_deg = 66.0
        self.update()

    # ── Mouse interaction (orbit + zoom) ──────────────────────────────────────

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._last_mouse = event.position()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._last_mouse is None:
            return
        delta = event.position() - self._last_mouse
        self._last_mouse = event.position()
        self._yaw_deg = (self._yaw_deg + delta.x() * 0.4) % 360.0
        self._pitch_deg = max(12.0, min(85.0, self._pitch_deg + delta.y() * 0.35))
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._last_mouse = None

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y() / 120.0
        self._distance = max(8.0, min(48.0, self._distance - delta * 1.5))
        self.update()

    # ── OpenGL lifecycle ──────────────────────────────────────────────────────

    def initializeGL(self) -> None:
        self._resource_context = self.context()
        self._resource_context.aboutToBeDestroyed.connect(
            self._release_gl_resources, Qt.ConnectionType.DirectConnection
        )
        try:
            self._initialize_resources()
        except BaseException:
            self._release_gl_resources()
            raise

    def _initialize_resources(self) -> None:
        glClearColor(0.0, 0.0, 0.0, 1.0)
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

        self._bar_prog = compileProgram(
            compileShader(_BAR_VERT, 0x8B31),  # GL_VERTEX_SHADER
            compileShader(_BAR_FRAG, 0x8B30),  # GL_FRAGMENT_SHADER
        )
        self._line_prog = compileProgram(
            compileShader(_LINE_VERT, 0x8B31),
            compileShader(_LINE_FRAG, 0x8B30),
        )
        self._label_prog = compileProgram(
            compileShader(_LABEL_VERT, 0x8B31),
            compileShader(_LABEL_FRAG, 0x8B30),
        )

        # Bar VAO + static unit cube VBO + dynamic instance VBO
        cube = _unit_cube_vertices()
        self._bar_vao = glGenVertexArrays(1)
        self._cube_vbo = glGenBuffers(1)
        self._inst_vbo = glGenBuffers(1)

        glBindVertexArray(self._bar_vao)

        glBindBuffer(GL_ARRAY_BUFFER, self._cube_vbo)
        glBufferData(GL_ARRAY_BUFFER, cube.nbytes, cube, GL_STATIC_DRAW)
        stride = 6 * 4
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(0))
        glEnableVertexAttribArray(1)
        glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(12))

        # Instance buffer: pos(3) + scale(3) + color(4) = 10 floats (40 bytes)
        glBindBuffer(GL_ARRAY_BUFFER, self._inst_vbo)
        glBufferData(GL_ARRAY_BUFFER, 40, None, GL_DYNAMIC_DRAW)
        inst_stride = 10 * 4
        glEnableVertexAttribArray(2)
        glVertexAttribPointer(2, 3, GL_FLOAT, GL_FALSE, inst_stride, ctypes.c_void_p(0))
        glVertexAttribDivisor(2, 1)

        glEnableVertexAttribArray(3)
        glVertexAttribPointer(3, 3, GL_FLOAT, GL_FALSE, inst_stride, ctypes.c_void_p(12))
        glVertexAttribDivisor(3, 1)

        glEnableVertexAttribArray(4)
        glVertexAttribPointer(4, 4, GL_FLOAT, GL_FALSE, inst_stride, ctypes.c_void_p(24))
        glVertexAttribDivisor(4, 1)

        # Line VAO + dynamic VBO (pos3 + color4 = 7 floats)
        self._line_vao = glGenVertexArrays(1)
        self._line_vbo = glGenBuffers(1)
        glBindVertexArray(self._line_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self._line_vbo)
        glBufferData(GL_ARRAY_BUFFER, 28, None, GL_DYNAMIC_DRAW)
        line_stride = 7 * 4
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, line_stride, ctypes.c_void_p(0))
        glEnableVertexAttribArray(1)
        glVertexAttribPointer(1, 4, GL_FLOAT, GL_FALSE, line_stride, ctypes.c_void_p(12))

        # Label quad VAO + dynamic VBO (pos3 + uv2 = 5 floats)
        self._label_vao = glGenVertexArrays(1)
        self._label_vbo = glGenBuffers(1)
        glBindVertexArray(self._label_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self._label_vbo)
        glBufferData(GL_ARRAY_BUFFER, 30 * 4, None, GL_DYNAMIC_DRAW)
        lbl_stride = 5 * 4
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, lbl_stride, ctypes.c_void_p(0))
        glEnableVertexAttribArray(1)
        glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, lbl_stride, ctypes.c_void_p(12))

        glBindVertexArray(0)
        self._gl_ready = True

    def resizeGL(self, w: int, h: int) -> None:
        glViewport(0, 0, max(1, w), max(1, h))

    def paintGL(self) -> None:
        if not self._gl_ready:
            return

        self._delete_retired_label_textures()
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

        aspect = self.width() / max(1, self.height())
        vp = self._compute_vp_matrix(aspect)

        self._draw_grid_and_playhead(vp)
        self._draw_note_bars(vp)

        # Measure labels are navigational annotations.
        # Keep them visible over the musical geometry.
        glDisable(GL_DEPTH_TEST)
        try:
            self._draw_bar_labels(vp)
        finally:
            glEnable(GL_DEPTH_TEST)

    # ── Rendering helpers ─────────────────────────────────────────────────────

    def _active_measure_interval(self):
        """Return the current measure's absolute time interval."""
        geometry = self._measure_geometry

        if len(geometry.starts) == 0:
            return None

        index = int(np.searchsorted(
            geometry.starts,
            self._playhead_sec,
            side="right",
        )) - 1

        index = max(0, min(index, len(geometry.starts) - 1))

        return (
            float(geometry.starts[index]),
            float(geometry.ends[index]),
        )

    def _camera_center_x(self) -> float:
        """Keep the playback position at the camera's focal point."""
        return 0.0

    def _visible_time_bounds(self) -> tuple[float, float]:
        """Retain the existing window and include the active measure."""
        lower = self._playhead_sec - self.WINDOW_BACK_SEC
        upper = self._playhead_sec + self.WINDOW_AHEAD_SEC

        interval = self._active_measure_interval()

        if interval is not None:
            lower = min(lower, interval[0])
            upper = max(upper, interval[1])

        return lower, upper

    def _compute_vp_matrix(self, aspect: float) -> np.ndarray:
        yaw = math.radians(self._yaw_deg)
        pitch = math.radians(self._pitch_deg)
        center_x = self._camera_center_x()

        target = np.array(
            [center_x, 0.8, 0.0], dtype=np.float32
        )

        horiz = self._distance * math.cos(pitch)
        eye = np.array([
            target[0] + horiz * math.sin(yaw),
            target[1] + self._distance * math.sin(pitch),
            target[2] + horiz * math.cos(yaw),
        ], dtype=np.float32)
        up = np.array([0.0, 1.0, 0.0], dtype=np.float32)

        # Maintain a useful horizontal field of view
        # when the visualization pane becomes narrow.
        aspect = max(aspect, 1e-4)
        half_angle = math.tan(math.radians(45.0) * 0.5)
        half_angle *= max(1.0, 1.5 / aspect)
        fov = math.degrees(2.0 * math.atan(half_angle))

        proj = _perspective(fov, aspect, 0.1, 150.0)
        view = _look_at(eye, target, up)
        return (proj @ view).astype(np.float32)

    def _draw_grid_and_playhead(self, vp: np.ndarray) -> None:
        lower, upper = self._visible_time_bounds()
        x_min = (lower - self._playhead_sec) * self.TIME_SCALE
        x_max = (upper - self._playhead_sec) * self.TIME_SCALE
        z_half = self._channel_half_extent

        verts: list[float] = []

        # Occupied channel lane lines
        for ch, z in self._channel_positions.items():
            alpha = 0.22 if self._visible[ch] else 0.06
            col = (0.45, 0.45, 0.50, alpha)
            verts.extend([x_min, 0.0, z, *col, x_max, 0.0, z, *col])

        # Scrolling 1-second time markers
        first_sec = math.floor(lower)
        last_sec = math.ceil(upper)
        for sec in range(max(0, first_sec), last_sec + 1):
            x = (sec - self._playhead_sec) * self.TIME_SCALE
            if x_min <= x <= x_max:
                col = (0.28, 0.28, 0.34, 0.28) if sec % 4 == 0 else (0.18, 0.18, 0.22, 0.16)
                verts.extend([x, 0.0, -z_half, *col, x, 0.0, z_half, *col])

        # Red perpendicular bar markers at true measure boundaries.
        geometry = self._measure_geometry
        bar_col = (0.95, 0.18, 0.18, 0.65)

        for idx in geometry.marker_range(lower, upper):
            b_sec = float(geometry.starts[idx])
            x = (b_sec - self._playhead_sec) * self.TIME_SCALE

            if x_min <= x <= x_max:
                verts.extend([
                    x, 0.005, -z_half, *bar_col,
                    x, 0.005, z_half, *bar_col,
                ])

        # Glowing playhead line at X = 0
        ph_col = (1.0, 0.92, 0.65, 0.85)
        verts.extend([0.0, 0.01, -z_half - 0.5, *ph_col, 0.0, 0.01, z_half + 0.5, *ph_col])
        verts.extend([0.0, self.MAX_BAR_HEIGHT + 0.2, -z_half - 0.5, 1.0, 0.92, 0.65, 0.25,
                      0.0, self.MAX_BAR_HEIGHT + 0.2, z_half + 0.5, 1.0, 0.92, 0.65, 0.25])

        line_arr = np.array(verts, dtype=np.float32)

        glUseProgram(self._line_prog)
        loc = glGetUniformLocation(self._line_prog, "uVP")
        glUniformMatrix4fv(loc, 1, GL_FALSE, vp.T)

        glBindVertexArray(self._line_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self._line_vbo)
        glBufferData(GL_ARRAY_BUFFER, line_arr.nbytes, line_arr, GL_DYNAMIC_DRAW)
        glLineWidth(1.0)
        glDrawArrays(GL_LINES, 0, len(line_arr) // 7)
        glBindVertexArray(0)

    def _clear_label_cache(self) -> None:
        # Document updates need not have an OpenGL context current.
        self._retired_label_textures.extend(
            item[0] for item in self._label_tex_cache.values()
        )
        self._label_tex_cache.clear()

    def _delete_retired_label_textures(self) -> None:
        if self._retired_label_textures:
            glDeleteTextures(self._retired_label_textures)
            self._retired_label_textures.clear()

    def _release_gl_resources(self) -> None:
        context = self._resource_context
        if context is None:
            return
        self._gl_ready = False
        programs = ("_bar_prog", "_line_prog", "_label_prog")
        buffers = ("_cube_vbo", "_inst_vbo", "_line_vbo", "_label_vbo")
        arrays = ("_bar_vao", "_line_vao", "_label_vao")
        was_current = QOpenGLContext.currentContext() == context
        try:
            if not was_current:
                self.makeCurrent()
            if QOpenGLContext.currentContext() == context:
                self._clear_label_cache()
                self._delete_retired_label_textures()
                glUseProgram(0)
                for name in programs:
                    if getattr(self, name):
                        glDeleteProgram(getattr(self, name))
                ids = [getattr(self, name) for name in buffers if getattr(self, name)]
                if ids:
                    glDeleteBuffers(len(ids), ids)
                ids = [getattr(self, name) for name in arrays if getattr(self, name)]
                if ids:
                    glDeleteVertexArrays(len(ids), ids)
        finally:
            # Never carry object names into a different context.
            for name in programs + buffers + arrays:
                setattr(self, name, 0)
            self._label_tex_cache.clear()
            self._retired_label_textures.clear()
            self._resource_context = None
            context.aboutToBeDestroyed.disconnect(self._release_gl_resources)
            if not was_current and QOpenGLContext.currentContext() == context:
                self.doneCurrent()

    def _get_bar_label_texture(self, bar_num: int) -> tuple[int, float, float]:
        cached = self._label_tex_cache.get(bar_num)
        if cached is not None:
            return cached

        text = str(bar_num)
        font = QFont("Monospace", 24, QFont.Weight.Bold)
        metrics = QFontMetrics(font)
        pad = 6
        w = max(16, metrics.horizontalAdvance(text) + pad * 2)
        h = max(16, metrics.height() + pad)

        img = QImage(w, h, QImage.Format.Format_RGBA8888)
        img.fill(QColor(0, 0, 0, 0))
        painter = QPainter(img)
        painter.setFont(font)
        painter.setPen(QColor(245, 95, 95, 220))
        painter.drawText(img.rect(), Qt.AlignmentFlag.AlignCenter, text)
        painter.end()

        tex_id = int(glGenTextures(1))
        glBindTexture(GL_TEXTURE_2D, tex_id)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        ptr = img.constBits()
        glTexImage2D(
            GL_TEXTURE_2D, 0, GL_RGBA, w, h, 0,
            GL_RGBA, GL_UNSIGNED_BYTE, bytes(ptr),
        )
        glBindTexture(GL_TEXTURE_2D, 0)

        world_h = 0.72
        world_w = world_h * (w / max(1, h))
        entry = (tex_id, world_w, world_h)
        self._label_tex_cache[bar_num] = entry
        return entry

    def _draw_bar_labels(self, vp: np.ndarray) -> None:
        geometry = self._measure_geometry

        lower, upper = self._visible_time_bounds()

        visible_labels = geometry.label_range(lower, upper)

        if not visible_labels:
            return

        lower, upper = self._visible_time_bounds()
        x_min = (lower - self._playhead_sec) * self.TIME_SCALE
        x_max = (upper - self._playhead_sec) * self.TIME_SCALE
        z_half = self._channel_half_extent
        z_center = z_half + 0.85  # outside the front edge of the lane grid
        y = 0.008

        glUseProgram(self._label_prog)
        loc_vp = glGetUniformLocation(self._label_prog, "uVP")
        loc_tex = glGetUniformLocation(self._label_prog, "uTex")
        glUniformMatrix4fv(loc_vp, 1, GL_FALSE, vp.T)
        glUniform1i(loc_tex, 0)

        glActiveTexture(GL_TEXTURE0)
        glBindVertexArray(self._label_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self._label_vbo)

        for idx in visible_labels:
            b = int(geometry.indices[idx])
            b_sec = float(geometry.starts[idx])
            next_sec = float(geometry.ends[idx])

            x0 = (b_sec - self._playhead_sec) * self.TIME_SCALE
            x1 = (next_sec - self._playhead_sec) * self.TIME_SCALE
            x_mid = 0.5 * (x0 + x1)
            if x_mid < x_min or x_mid > x_max:
                continue

            tex_id, world_w, world_h = self._get_bar_label_texture(b + 1)
            hw = min(world_w * 0.5, max(0.15, (x1 - x0) * 0.4))
            hh = world_h * 0.5

            # Flat floor quad facing +Y, readable from default top-down camera
            quad = np.array([
                x_mid - hw, y, z_center - hh, 0.0, 0.0,
                x_mid - hw, y, z_center + hh, 0.0, 1.0,
                x_mid + hw, y, z_center + hh, 1.0, 1.0,
                x_mid - hw, y, z_center - hh, 0.0, 0.0,
                x_mid + hw, y, z_center + hh, 1.0, 1.0,
                x_mid + hw, y, z_center - hh, 1.0, 0.0,
            ], dtype=np.float32)

            glBindTexture(GL_TEXTURE_2D, tex_id)
            glBufferData(GL_ARRAY_BUFFER, quad.nbytes, quad, GL_DYNAMIC_DRAW)
            glDrawArrays(GL_TRIANGLES, 0, 6)

        glBindTexture(GL_TEXTURE_2D, 0)
        glBindVertexArray(0)

    def _draw_note_bars(self, vp: np.ndarray) -> None:
        if self._doc is None or len(self._doc.notes) == 0:
            return

        notes = self._doc.notes
        lower, upper = self._visible_time_bounds()
        t_min = lower - 4.0  # lookback for long held notes
        t_max = upper

        lo = int(np.searchsorted(self._start_secs, t_min, side="left"))
        hi = int(np.searchsorted(self._start_secs, t_max, side="right"))
        if lo >= hi:
            return

        window_notes = notes[lo:hi]
        any_solo = any(self._solo)
        instances: list[float] = []

        for n in window_notes:
            ch = int(n["channel"])
            if not (0 <= ch < 16) or not self._visible[ch]:
                continue

            start_s = float(n["start_sec"])
            dur_s = float(n["duration_sec"])
            end_s = start_s + dur_s
            if end_s < lower:
                continue

            vel = float(n["velocity"])
            silenced = (not self._solo[ch]) if any_solo else self._muted[ch]

            x_start = (start_s - self._playhead_sec) * self.TIME_SCALE
            width = max(0.08, dur_s * self.TIME_SCALE)
            x_center = x_start + width * 0.5
            z = self._channel_positions[ch]

            height = max(0.08, (vel / 127.0) * self.MAX_BAR_HEIGHT)
            if silenced:
                height *= 0.25

            r, g, b = _velocity_color(vel)
            alpha = 0.28 if silenced else 0.92

            diag_sev = self._note_diagnostic_severity(ch, int(n["bar"]) + 1)
            if not silenced and diag_sev == "error":
                r, g, b = 0.96, 0.24, 0.22
            elif not silenced and diag_sev == "warning":
                r, g, b = 0.98, 0.62, 0.14

            # Bright white/gold highlight as the note crosses the playhead
            if not silenced and start_s <= self._playhead_sec <= end_s:
                r, g, b = 1.0, 0.96, 0.78
                alpha = 1.0
                height *= 1.08

            instances.extend([
                x_center, 0.0, z,
                width, height, 0.42,
                r, g, b, alpha,
            ])

        if not instances:
            return

        inst_arr = np.array(instances, dtype=np.float32)
        count = len(inst_arr) // 10

        glUseProgram(self._bar_prog)
        loc = glGetUniformLocation(self._bar_prog, "uVP")
        glUniformMatrix4fv(loc, 1, GL_FALSE, vp.T)

        glBindVertexArray(self._bar_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self._inst_vbo)
        glBufferData(GL_ARRAY_BUFFER, inst_arr.nbytes, inst_arr, GL_DYNAMIC_DRAW)
        glDrawArraysInstanced(GL_TRIANGLES, 0, 36, count)
        glBindVertexArray(0)
