"""Read-only graphical workspace for performance editing.

All horizontal geometry uses musical ticks. No mutation
of the document or playback state occurs in this module.
"""

from __future__ import annotations

import numpy as np

from PySide6.QtCore import (
    QEvent,
    QPointF,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QMenuBar,
    QMenu,
    QInputDialog,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QScrollBar,
    QSlider,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from midi_studio.midi.source import seconds_to_tick
from midi_studio.ui.performance_geometry import (
    TickViewport,
    build_note_indexes,
    musical_markers,
    measure_viewport,
)
from midi_studio.ui.viewport_pitch import CHANNEL_COLORS

from midi_studio.ui.tempo_geometry import TempoCurve
from midi_studio.ui.dynamics_geometry import DynamicsIndex

from midi_studio.midi.tempo_edit import (
    MIN_BPM,
    MAX_BPM,
)

from midi_studio.ui.performance_selection import (
    SnapMode,
    select_passage,
    snap_tick,
)


class PerformanceCanvas(QWidget):
    staff_context_requested = Signal(object)
    """Shared overview/detail canvas with cached note indexes."""

    OVERVIEW_BINS = 512
    DEFAULT_STAFF_HEIGHT = 64
    MIN_STAFF_HEIGHT = 36
    MAX_STAFF_HEIGHT = 192
    RULER_BOTTOM = 112
    TEMPO_HEIGHT = 100
    LANES_TOP = RULER_BOTTOM + TEMPO_HEIGHT
    BOTTOM_MARGIN = 8

    selection_changed = Signal(object)
    instrument_selection_changed = Signal(object)
    navigation_requested = Signal(object)
    navigation_started = Signal()

    point_requested = Signal(object)
    point_cancelled = Signal()
    dynamics_point_requested = Signal(object)
    dynamics_draw_started = Signal()
    dynamics_draw_finished = Signal(object)
    dynamics_draw_cancelled = Signal()
    contour_started = Signal()
    contour_changed = Signal(object)
    contour_finished = Signal(object)
    contour_cancelled = Signal()

    vertical_geometry_changed = Signal()
    vertical_offset_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setMinimumSize(420, 260)
        self.setFocusPolicy(
            Qt.FocusPolicy.StrongFocus
        )

        self._selection = None
        self._selection_anchor = None
        self._selection_before_drag = None

        self._selected_channels = frozenset()
        self._instrument_anchor = None
        self._overview_drag = None

        self._snap_mode = SnapMode.MEASURE
        self._subdivision = 2

        self._gesture_snap_mode = SnapMode.MEASURE
        self._gesture_subdivision = 2

        self._doc = None
        self._tempo_curve = TempoCurve(())
        self._tempo_scale = "standard"
        self._tempo_preview = None
        self._point_mode = False
        self._compact_direct = False
        self._explicit_points = ()
        self._point_selected = None
        self._point_drag = None
        self._point_token = None
        self._contour_enabled = False
        self._contour_points = None
        self._contour_axis = None
        self._contour_viewport = None
        self._indexes = {}
        self._overview = {}
        self._dynamics = DynamicsIndex()
        self._dynamics_preview = None
        self.dynamics_parameter = "velocity"
        self._dynamics_draw = False
        self._dynamics_stroke = None
        self._dp_mode = False
        self._dp_points = ()
        self._dp_token = None
        self._dp_selected = None
        self._dp_drag = None
        self._dp_preview = None

        self._viewport = TickViewport.fit(0)
        self._playhead_tick = 0.0

        # Main-window visibility is observed separately
        # from the local Performance Editor display filter.
        self._visible = [True] * 16
        self._displayed = [True] * 16
        self._local_display_enabled = False

        self._staff_height = self.DEFAULT_STAFF_HEIGHT
        self._staff_heights = {}
        self._vertical_offset = 0

    @property
    def viewport(self):
        return self._viewport

    @property
    def selected_channels(self):
        """Explicit editing targets, independent of visibility."""

        return tuple(sorted(self._selected_channels))

    @property
    def hidden_selected_channels(self):
        return tuple(sorted(
            self._selected_channels
            - set(self.active_channels)
        ))

    def set_selected_channels(self, channels):
        selected = frozenset(channels)

        if not selected.issubset(
            self.available_channels
        ):
            raise ValueError("Unknown instrument channel")

        if selected == self._selected_channels:
            return

        self._selected_channels = selected

        self.instrument_selection_changed.emit(
            self.selected_channels
        )

        self.update()

    def clear_instrument_selection(self):
        self._instrument_anchor = None
        self.set_selected_channels(())

    def select_displayed_instruments(self):
        self._instrument_anchor = None

        self.set_selected_channels(
            self.active_channels
        )

    def select_instrument(
        self, channel, *, toggle=False, extend=False
    ):
        displayed = self.active_channels

        if channel not in displayed:
            raise ValueError(
                "Instrument must be displayed for direct selection"
            )

        selected = set(self._selected_channels)

        if (
            extend
            and self._instrument_anchor in displayed
        ):
            anchor_index = displayed.index(
                self._instrument_anchor
            )

            channel_index = displayed.index(channel)

            first = min(
                anchor_index, channel_index
            )

            last = max(
                anchor_index, channel_index
            )

            interval = set(
                displayed[first:last + 1]
            )

            selected = (
                selected | interval
                if toggle
                else interval
            )

        elif toggle:
            if channel in selected:
                selected.remove(channel)
            else:
                selected.add(channel)

            self._instrument_anchor = channel

        else:
            selected = {channel}
            self._instrument_anchor = channel

        self.set_selected_channels(selected)

    def instrument_at(self, x, y):
        """Resolve a visible staff label to its channel."""

        left = min(
            220.0 if self._compact_direct else 180.0, self.width() * 0.30
        )

        bottom = self.height() - self.BOTTOM_MARGIN

        if not (
            0 <= x < left
            and self.LANES_TOP <= y < bottom
        ):
            return None

        for channel, top, height in self.lane_geometry():
            if top <= y < top + height:
                return channel

        return None

    @property
    def available_channels(self):
        return tuple(sorted(self._indexes))

    @property
    def active_channels(self):
        flags = (
            self._displayed
            if self._local_display_enabled
            else self._visible
        )

        return tuple(
            channel
            for channel in self.available_channels
            if flags[channel]
        )

    def set_displayed_channels(self, channels):
        channels = set(channels)

        if not channels.issubset(
            self.available_channels
        ):
            raise ValueError("Unknown instrument channel")

        self._local_display_enabled = True

        self._displayed = [
            channel in channels
            for channel in range(16)
        ]

        self._refresh_vertical_geometry()

    def follow_main_visibility(self):
        self._local_display_enabled = False
        self._refresh_vertical_geometry()

    @property
    def vertical_offset(self):
        return self._vertical_offset

    @property
    def staff_height(self):
        return self._staff_height

    def channel_height(self, channel):
        return self._staff_heights.get(
            channel, self._staff_height
        )

    def available_lane_height(self):
        return max(
            0,
            self.height()
            - self.LANES_TOP
            - self.BOTTOM_MARGIN,
        )

    def total_lane_height(self):
        return sum(
            self.channel_height(ch)
            for ch in self.active_channels
        )

    def maximum_vertical_offset(self):
        return max(
            0,
            self.total_lane_height()
            - self.available_lane_height(),
        )

    def set_vertical_offset(self, offset):
        offset = min(
            max(0, int(offset)),
            self.maximum_vertical_offset(),
        )

        if offset == self._vertical_offset:
            return

        self._vertical_offset = offset
        self.vertical_offset_changed.emit(offset)
        self.update()

    def _refresh_vertical_geometry(self):
        self.set_vertical_offset(
            self._vertical_offset
        )
        self.vertical_geometry_changed.emit()
        self.update()

    def set_staff_height(self, height):
        height = min(
            self.MAX_STAFF_HEIGHT,
            max(self.MIN_STAFF_HEIGHT, int(height)),
        )

        self._staff_height = height

        # A global adjustment intentionally resets
        # individual height overrides.
        self._staff_heights.clear()

        self._refresh_vertical_geometry()

    def set_channel_height(self, channel, height):
        if not 0 <= channel < 16:
            raise ValueError("Invalid MIDI channel")

        height = min(
            self.MAX_STAFF_HEIGHT,
            max(self.MIN_STAFF_HEIGHT, int(height)),
        )

        self._staff_heights[channel] = height
        self._refresh_vertical_geometry()

    def lane_geometry(self):
        """Return visible staff rectangles in canvas coordinates."""

        top = self.LANES_TOP
        bottom = self.height() - self.BOTTOM_MARGIN

        if bottom <= top:
            return ()

        y = top - self._vertical_offset
        result = []

        for channel in self.active_channels:
            height = self.channel_height(channel)

            if y < bottom and y + height > top:
                result.append(
                    (channel, y, height)
                )

            y += height

            if y >= bottom:
                break

        return tuple(result)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh_vertical_geometry()

    def overview_rect(self):
        left = min(
            220.0 if self._compact_direct else 180.0, self.width() * 0.30
        )

        return QRectF(
            left,
            22,
            max(0.0, self.width() - 8.0 - left),
            54,
        )

    def _overview_tick(self, x):
        rect = self.overview_rect()

        if rect.width() <= 0:
            return 0.0

        ratio = (
            (x - rect.left())
            / rect.width()
        )

        ratio = min(1.0, max(0.0, ratio))

        return ratio * self._viewport.total_ticks

    def _begin_overview_drag(self, point):
        if not self.available_channels:
            return False

        rect = self.overview_rect()

        if not rect.contains(point):
            return False

        view = self._viewport
        tick = self._overview_tick(point.x())

        left_x = (
            rect.left()
            + rect.width()
            * view.start
            / view.total_ticks
        )

        right_x = (
            rect.left()
            + rect.width()
            * view.end
            / view.total_ticks
        )

        edge_width = min(
            5.0,
            (right_x - left_x) / 3,
        )

        if abs(point.x() - left_x) <= edge_width:
            kind = "left"

        elif abs(point.x() - right_x) <= edge_width:
            kind = "right"

        else:
            kind = "pan"

        if view.start <= tick <= view.end:
            offset = tick - view.start

        else:
            offset = view.span / 2
            kind = "pan"

        self._overview_drag = (
            kind, view, offset
        )

        self.navigation_started.emit()

        self._move_overview_drag(point.x())

        return True

    def _move_overview_drag(self, x):
        if self._overview_drag is None:
            return

        kind, original, offset = self._overview_drag
        tick = self._overview_tick(x)

        extent = original.total_ticks

        if kind == "left":
            start = min(
                max(0.0, tick),
                original.end - 1.0,
            )

            end = original.end

        elif kind == "right":
            start = original.start

            end = min(
                extent,
                max(start + 1.0, tick),
            )

        else:
            start = min(
                max(0.0, tick - offset),
                extent - original.span,
            )

            end = min(
                extent,
                start + original.span,
            )

        candidate = TickViewport(
            start, end, extent
        )

        self.navigation_requested.emit(candidate)

    def wheelEvent(self, event):
        if event.modifiers() & (
            Qt.KeyboardModifier.ControlModifier
        ):
            if self._doc is None:
                event.ignore()
                return

            delta = event.angleDelta().y()

            if not delta:
                delta = event.pixelDelta().y() * 3

            anchor = self._selection_tick(
                event.position().x()
            )

            if delta and anchor is not None:
                exponent = min(
                    4.0,
                    max(-4.0, delta / 480.0),
                )

                candidate = self._viewport.zoom(
                    2.0 ** exponent,
                    anchor,
                )

                self.navigation_started.emit()

                self.navigation_requested.emit(
                    candidate
                )

                event.accept()
            else:
                event.ignore()

            return

        pixel_delta = event.pixelDelta().y()

        if pixel_delta:
            delta = pixel_delta
        else:
            delta = round(
                event.angleDelta().y()
                / 120
                * self._staff_height
            )

        if delta:
            self.set_vertical_offset(
                self._vertical_offset - delta
            )
            event.accept()
        else:
            event.ignore()

    @property
    def snap_mode(self):
        return self._snap_mode

    @property
    def subdivision(self):
        return self._subdivision

    def set_snapping(self, mode, subdivision=2):
        mode = SnapMode(mode)

        if subdivision not in (2, 4, 8):
            raise ValueError("Invalid beat subdivision")

        self._snap_mode = mode
        self._subdivision = subdivision

        # Existing passages and in-progress gestures
        # retain their original musical coordinates.
        self.update()

    @property
    def selection(self):
        return self._selection

    def _set_selection(self, selection):
        if selection == self._selection:
            return

        self._selection = selection

        self.selection_changed.emit(selection)
        self.update()

    def clear_selection(self):
        self._selection_anchor = None
        self._selection_before_drag = None
        self._set_selection(None)

    def cancel_selection_gesture(self):
        if self._selection_anchor is None:
            return

        previous = self._selection_before_drag

        self._selection_anchor = None
        self._selection_before_drag = None

        self._set_selection(previous)

    def _selection_tick(self, x):
        left = min(
            220.0 if self._compact_direct else 180.0, self.width() * 0.30
        )

        right = self.width() - 8.0
        width = right - left

        if width <= 0:
            return None

        x = min(right, max(left, x))

        return self._viewport.x_to_tick(
            x - left, width
        )

    def _update_selection_gesture(self, x):
        if (
            self._doc is None
            or self._doc.measure_map is None
            or self._selection_anchor is None
        ):
            return

        tick = self._selection_tick(x)

        if tick is None:
            return

        self._set_selection(
            select_passage(
                self._doc.measure_map,
                self._selection_anchor,
                tick,
                self._gesture_snap_mode,
                self._gesture_subdivision,
            )
        )

    @property
    def contour_active(self):
        return self._contour_points is not None

    def set_contour_enabled(self, enabled):
        self._contour_enabled = bool(enabled)

        if not enabled:
            self.cancel_contour()

    def cancel_contour(self):
        if not self.contour_active:
            return

        self._contour_points = None
        self._contour_axis = None
        self._contour_viewport = None

        self.contour_cancelled.emit()

    def _contour_sample(self, point):
        if not self.contour_active:
            return False

        if (
            self._viewport
            != self._contour_viewport
        ):
            self.cancel_contour()
            return False

        selection = self.selection

        if selection is None:
            self.cancel_contour()
            return False

        rect = self.tempo_rect()

        if rect.width() <= 0:
            return False

        raw_tick = self._selection_tick(
            point.x()
        )

        if raw_tick is None:
            return False

        tick = snap_tick(
            self._doc.measure_map,
            raw_tick,
            self._gesture_snap_mode,
            self._gesture_subdivision,
        )

        tick = min(
            selection.end_tick,
            max(
                selection.start_tick,
                tick,
            ),
        )

        low, high = self._contour_axis

        fraction = 1.0 - (
            (point.y() - rect.top())
            / rect.height()
        )

        fraction = max(
            0.0, min(1.0, fraction)
        )

        bpm = round(
            min(
                MAX_BPM,
                max(
                    MIN_BPM,
                    low + fraction * (high - low),
                ),
            ),
            1,
        )

        self._contour_points[tick] = bpm

        # Bound gesture storage as well as the
        # final MIDI event count.

        if len(self._contour_points) > 1024:
            keys = sorted(
                self._contour_points
            )

            retained = keys[::2]

            if keys[-1] not in retained:
                retained.append(keys[-1])

            self._contour_points = {
                key: self._contour_points[key]
                for key in retained
            }

        self.contour_changed.emit(
            tuple(
                self._contour_points.items()
            )
        )

        return True

    def _begin_contour(self, point):
        if not self._contour_enabled:
            return False

        if self.selection is None:
            return False

        if not self.tempo_rect().contains(point):
            return False

        tick = self._selection_tick(
            point.x()
        )

        if tick is None or not (
            self.selection.start_tick
            <= tick
            < self.selection.end_tick
        ):
            return False

        self.setFocus()

        self.navigation_started.emit()

        self.contour_started.emit()

        self._gesture_snap_mode = self._snap_mode
        self._gesture_subdivision = self._subdivision

        # Freeze the coordinate scale during a
        # gesture so preview cannot alter input.

        self._contour_axis = (
            self._tempo_curve.minimum,
            self._tempo_curve.maximum,
        )

        self._contour_viewport = self._viewport
        self._contour_points = {}

        return self._contour_sample(point)

    def set_explicit_points(self, points, token):
        self._explicit_points = tuple(points)
        self._point_token = token
        self._point_selected = None
        self._point_drag = None
        self.update()

    def _point_position(self, point):
        rect = self.tempo_rect()
        return QPointF(
            rect.left() + self._viewport.tick_to_x(point.tick, rect.width()),
            self._tempo_curve.bpm_to_y(point.bpm, rect.top(), rect.height()),
        )

    def _hit_point(self, position):
        hits = []
        for point in self._explicit_points:
            if not self._viewport.start <= point.tick <= self._viewport.end:
                continue
            p = self._point_position(point)
            distance = (p.x()-position.x())**2 + (p.y()-position.y())**2
            if distance <= 64:
                hits.append((distance, point.tick, point.track, point.index, point))
        return min(hits)[-1] if hits else None

    def _point_coordinates(self, position, drag=None):
        rect = self.tempo_rect()
        if drag is None:
            tick = self._selection_tick(position.x())
            bpm = self._tempo_curve.y_to_bpm(position.y(), rect.top(), rect.height())
        else:
            target, origin, viewport, bounds, snapping = drag
            if viewport != self._viewport:
                raise ValueError("Viewport changed")
            low, high = bounds
            dx = position.x() - origin.x()
            dy = position.y() - origin.y()
            tick = target.tick if abs(dx) < 4 else self._selection_tick(self._point_position(target).x() + dx)
            bpm = target.bpm - dy * (high-low) / max(1, rect.height())
        if drag is None or abs(position.x()-drag[1].x()) >= 4:
            mode, division = (self._snap_mode, self._subdivision) if drag is None else drag[4]
            tick = snap_tick(self._doc.measure_map, tick, mode, division)
        if drag is not None and abs(position.y()-drag[1].y()) < 4:
            bpm = None  # Preserve exact source tempo on horizontal-only motion.
        else:
            bpm = round(max(MIN_BPM, min(MAX_BPM, bpm)), 1)
        return tick, bpm

    def _request_point_move(self, position, commit):
        drag = self._point_drag
        if drag is None:
            return
        target, origin, *_ = drag
        if abs(position.x()-origin.x()) < 4 and abs(position.y()-origin.y()) < 4:
            self.point_cancelled.emit()
            return
        try:
            tick, bpm = self._point_coordinates(position, drag)
        except ValueError:
            self.point_cancelled.emit()
            return
        self.point_requested.emit((self._point_token, "move", target, tick, bpm, commit))

    def set_dynamics_points(self, points, token):
        self._dp_points = tuple(points)
        self._dp_token = token
        self._dp_selected = self._dp_drag = self._dp_preview = None
        self.update()

    def _dp_lane(self, position):
        if not self.LANES_TOP <= position.y() < self.height()-self.BOTTOM_MARGIN:
            return None
        if not self.tempo_rect().left() <= position.x() <= self.tempo_rect().right():
            return None
        return next((row for row in self.lane_geometry() if row[1] <= position.y() < row[1]+row[2]),None)

    def _dp_markers(self, channel, rect):
        # Offset coincident attacks without modifying musical ticks.
        groups = {}
        for p in self._dp_points:
            if p.channel == channel and self._viewport.start <= p.tick <= self._viewport.end:
                groups.setdefault(p.tick, []).append(p)
        for tick, group in groups.items():
            for i,p in enumerate(group):
                offset = (i-(len(group)-1)/2)*6 if self.dynamics_parameter == 'velocity' else 0
                x = rect.left()+self._viewport.tick_to_x(tick,rect.width())+offset
                y = rect.top()+5+max(1,rect.height()-10)*(1-p.value/127)
                yield p,QPointF(x,y)

    def _dp_hit(self, position, lane):
        channel,y,height = lane
        rect = QRectF(self.tempo_rect().left(),y,self.tempo_rect().width(),height)
        hits = [( (q.x()-position.x())**2+(q.y()-position.y())**2,p.track,p.index,p) for p,q in self._dp_markers(channel,rect)]
        if hits and min(hits)[0] <= 64:
            return min(hits)[-1]
        if self._compact_direct and self.dynamics_parameter == "velocity":
            bars = [(abs(q.x()-position.x()), abs(q.y()-position.y()), p.track, p.index, p)
                    for p,q in self._dp_markers(channel,rect)
                    if abs(q.x()-position.x()) <= 3 and q.y() <= position.y() <= rect.bottom()-5]
            return min(bars)[-1] if bars else None
        return None

    def _dp_move(self, position, commit):
        target, origin, lane, viewport = self._dp_drag
        if viewport != self._viewport or lane not in self.lane_geometry():
            self._dp_drag = self._dp_preview = None
            self.update(); return
        dx,dy = position.x()-origin.x(),position.y()-origin.y()
        tick = target.tick
        if self.dynamics_parameter != 'velocity' and abs(dx)>=4:
            tick = snap_tick(self._doc.measure_map,target.tick+dx*self._viewport.span/self.tempo_rect().width(),self._snap_mode,self._subdivision)
        value = target.value if abs(dy)<4 else max(1 if self.dynamics_parameter=='velocity' else 0,min(127,round(target.value-dy*127/max(1,lane[2]-10))))
        self._dp_preview = (target.channel,tick,value)
        self.update()
        if commit:
            self._dp_drag = self._dp_preview = None
            if (tick,value)!=(target.tick,target.value):
                self.dynamics_point_requested.emit((self._dp_token,'move',target.channel,target,tick,value))
            self.update()

    def mouseDoubleClickEvent(self, event):
        if self._dp_mode and self._dp_token is not None and event.button()==Qt.MouseButton.LeftButton:
            lane = self._dp_lane(event.position())
            if lane is not None:
                self._dp_drag = self._dp_preview = None
                if self.dynamics_parameter != 'velocity' and self._dp_hit(event.position(),lane) is None:
                    tick = snap_tick(self._doc.measure_map,self._selection_tick(event.position().x()),self._snap_mode,self._subdivision)
                    value = max(0,min(127,round(127*(1-(event.position().y()-lane[1]-5)/max(1,lane[2]-10)))))
                    self.dynamics_point_requested.emit((self._dp_token,'insert',lane[0],None,tick,value))
                event.accept(); return

        if (self._point_mode and self._point_token is not None
                and event.button() == Qt.MouseButton.LeftButton
                and self.tempo_rect().contains(event.position())):
            self._point_drag = None
            if self._hit_point(event.position()) is None:
                tick, bpm = self._point_coordinates(event.position())
                self.point_requested.emit((self._point_token, "insert", None, tick, bpm, True))
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def cancel_dynamics_stroke(self):
        if self._dynamics_stroke is not None:
            self._dynamics_stroke = None
            self.update()
            self.dynamics_draw_cancelled.emit()

    def _sample_dynamics_stroke(self, point):
        stroke = self._dynamics_stroke
        if stroke is None:
            return
        channel, y, height, viewport, selection, channels, parameter, points = stroke
        if (viewport != self._viewport or selection != self.selection or
                channels != self.selected_channels or parameter != self.dynamics_parameter or
                (channel, y, height) not in self.lane_geometry()):
            self.cancel_dynamics_stroke()
            return
        tick = self._selection_tick(point.x())
        if tick is None:
            self.cancel_dynamics_stroke()
            return
        tick = snap_tick(self._doc.measure_map, tick, self._snap_mode, self._subdivision)
        tick = min(selection.end_tick, max(selection.start_tick, tick))
        value = round(127 * (1-(point.y()-y-5)/max(1,height-10)))
        points[tick] = max(1 if parameter == "velocity" else 0, min(127,value))
        if len(points) > 1024:
            keys = sorted(points)
            for key in keys[1:-1:2]:
                del points[key]
        self.update()

    def _begin_dynamics_stroke(self, point):
        if not self._dynamics_draw or self.selection is None:
            return False
        if not (self.LANES_TOP <= point.y() < self.height()-self.BOTTOM_MARGIN and
                min(220.0 if self._compact_direct else 180.0,self.width()*0.30) <= point.x() <= self.width()-8):
            return False
        tick = self._selection_tick(point.x())
        if tick is None or not self.selection.start_tick <= tick < self.selection.end_tick:
            return False
        for channel,y,height in self.lane_geometry():
            if channel in self.selected_channels and y <= point.y() < y+height:
                self.setFocus()
                self.navigation_started.emit()
                self.dynamics_draw_started.emit()
                self._dynamics_stroke = (channel,y,height,self._viewport,self.selection,
                                         self.selected_channels,self.dynamics_parameter,{})
                self._sample_dynamics_stroke(point)
                return True
        return False

    def contextMenuEvent(self, event):
        channel = self.instrument_at(event.pos().x(), event.pos().y())
        if self._compact_direct and channel is not None:
            if channel not in self.selected_channels:
                self.set_selected_channels((channel,))
            self.staff_context_requested.emit(event.globalPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def mousePressEvent(self, event):
        if (
            event.button() != Qt.MouseButton.LeftButton
            or self._doc is None
            or self._doc.measure_map is None
        ):
            super().mousePressEvent(event)
            return

        point = event.position()

        if self._dp_mode and self._dp_token is not None:
            lane = self._dp_lane(point)
            if lane is not None:
                self.setFocus()
                self._point_selected = None
                self._dp_selected = self._dp_hit(point,lane)
                self._dp_drag = (self._dp_selected,point,lane,self._viewport) if self._dp_selected is not None else None
                self._dp_preview = None
                self.update(); event.accept(); return
        if self._begin_dynamics_stroke(point):
            event.accept()
            return
        if self._point_mode and self.tempo_rect().contains(point):
            self.setFocus()
            self.point_cancelled.emit()
            self._dp_selected = None
            self._point_selected = self._hit_point(point)
            if self._point_selected is not None:
                self._point_drag = (
                    self._point_selected, point, self._viewport,
                    (self._tempo_curve.minimum, self._tempo_curve.maximum),
                    (self._snap_mode, self._subdivision),
                )
            self.update()
            event.accept()
            return

        if self._begin_contour(point):
            event.accept()
            return

        if self._begin_overview_drag(point):
            self.setFocus()
            event.accept()
            return

        channel = self.instrument_at(
            point.x(), point.y()
        )

        if channel is not None:
            modifiers = event.modifiers()

            self.setFocus()

            self.select_instrument(
                channel,
                toggle=self._compact_direct or bool(
                    modifiers
                    & Qt.KeyboardModifier.ControlModifier
                ),
                extend=bool(
                    modifiers
                    & Qt.KeyboardModifier.ShiftModifier
                ),
            )

            event.accept()
            return

        left = min(
            220.0 if self._compact_direct else 180.0, self.width() * 0.30
        )

        right = self.width() - 8.0

        # Restrict passage gestures to the ruler.
        # Note events and the overview will acquire
        # distinct interaction semantics later.
        if not (
            left <= point.x() <= right
            and 88 <= point.y() < self.RULER_BOTTOM
        ):
            super().mousePressEvent(event)
            return

        tick = self._selection_tick(point.x())

        if tick is None:
            return

        self.setFocus()

        self.navigation_started.emit()

        self._selection_before_drag = self._selection
        self._selection_anchor = tick

        self._gesture_snap_mode = self._snap_mode
        self._gesture_subdivision = self._subdivision

        self._update_selection_gesture(point.x())
        event.accept()

    def mouseMoveEvent(self, event):
        if self._dp_drag is not None:
            self._dp_move(event.position(),False)
            event.accept(); return
        if self._dynamics_stroke is not None:
            self._sample_dynamics_stroke(event.position())
            event.accept()
            return
        if self._point_drag is not None:
            self._request_point_move(event.position(), False)
            event.accept()
            return
        if self.contour_active:
            self._contour_sample(
                event.position()
            )

            event.accept()
            return

        if self._overview_drag is not None:
            self._move_overview_drag(
                event.position().x()
            )
            event.accept()
            return

        if self._selection_anchor is None:
            super().mouseMoveEvent(event)
            return

        self._update_selection_gesture(
            event.position().x()
        )

        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button()==Qt.MouseButton.LeftButton and self._dp_drag is not None:
            self._dp_move(event.position(),True)
            event.accept(); return
        if event.button() == Qt.MouseButton.LeftButton and self._dynamics_stroke is not None:
            self._sample_dynamics_stroke(event.position())
            if self._dynamics_stroke is not None:
                points = tuple(self._dynamics_stroke[-1].items())
                self._dynamics_stroke = None
                self.update()
                self.dynamics_draw_finished.emit(points)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._point_drag is not None:
            self._request_point_move(event.position(), True)
            self._point_drag = None
            self.set_tempo_scale(self._tempo_scale)
            event.accept()
            return
        if (
            event.button()
            == Qt.MouseButton.LeftButton
            and self.contour_active
        ):
            self._contour_sample(
                event.position()
            )

            if self.contour_active:
                points = tuple(
                    self._contour_points.items()
                )

                self._contour_points = None
                self._contour_axis = None
                self._contour_viewport = None

                self.contour_finished.emit(points)

            event.accept()
            return

        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._overview_drag is not None
        ):
            self._move_overview_drag(
                event.position().x()
            )

            self._overview_drag = None

            event.accept()
            return

        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._selection_anchor is not None
        ):
            self._update_selection_gesture(
                event.position().x()
            )

            self._selection_anchor = None
            self._selection_before_drag = None

            event.accept()
            return

        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if self._dp_mode and event.key()==Qt.Key.Key_Escape and (not self._compact_direct or self._dp_selected is not None or self._dp_drag is not None):
            self._dp_selected = self._dp_drag = self._dp_preview = None
            self.update(); event.accept(); return
        if self._dp_mode and event.key()==Qt.Key.Key_Delete and (not self._compact_direct or self._dp_selected is not None):
            p = self._dp_selected
            if p is not None and self._dp_drag is None and self.dynamics_parameter != 'velocity':
                self.dynamics_point_requested.emit((self._dp_token,'delete',p.channel,p,None,None))
            event.accept(); return
        if event.key() == Qt.Key.Key_Escape and self._dynamics_stroke is not None:
            self.cancel_dynamics_stroke()
            event.accept()
            return
        if self._point_mode and event.key() == Qt.Key.Key_Delete:
            if self._point_selected is not None and self._point_drag is None:
                self.point_requested.emit((self._point_token, "delete", self._point_selected, None, None, True))
            event.accept()
            return
        if self._point_mode and event.key() == Qt.Key.Key_Escape and (not self._compact_direct or self._point_selected is not None or self._point_drag is not None):
            self._point_drag = None
            self._point_selected = None
            self.point_cancelled.emit()
            self.set_tempo_scale(self._tempo_scale)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape:
            if self.contour_active:
                self.cancel_contour()

            elif self._overview_drag is not None:
                original = self._overview_drag[1]

                self._overview_drag = None

                self.navigation_requested.emit(
                    original
                )

            elif self._selection_anchor is not None:
                self.cancel_selection_gesture()
            else:
                self.clear_selection()

            event.accept()
            return

        super().keyPressEvent(event)

    def _paint_passage_selection(
        self, painter, left, width, top, bottom
    ):
        selection = self._selection

        if selection is None:
            return

        view = self._viewport

        start = max(
            view.start, float(selection.start_tick)
        )

        end = min(
            view.end, float(selection.end_tick)
        )

        if end <= start:
            return

        x1 = left + view.tick_to_x(start, width)
        x2 = left + view.tick_to_x(end, width)

        painter.save()

        painter.setClipRect(
            QRectF(left, top, width, bottom - top)
        )

        painter.fillRect(
            QRectF(
                x1,
                top,
                max(1.0, x2 - x1),
                bottom - top,
            ),
            QColor(213, 180, 107, 42),
        )

        painter.setPen(
            QPen(QColor("#dfbc77"), 1.5)
        )

        if view.start <= selection.start_tick <= view.end:
            painter.drawLine(
                int(x1), int(top),
                int(x1), int(bottom),
            )

        if view.start <= selection.end_tick <= view.end:
            painter.drawLine(
                int(x2), int(top),
                int(x2), int(bottom),
            )

        for channel, y, height in self.lane_geometry():
            if channel not in self._selected_channels:
                continue

            lane_top = max(
                self.LANES_TOP, y
            )

            lane_bottom = min(
                bottom, y + height
            )

            if lane_bottom <= lane_top:
                continue

            painter.fillRect(
                QRectF(
                    x1,
                    lane_top,
                    max(1.0, x2 - x1),
                    lane_bottom - lane_top,
                ),
                QColor(213, 180, 107, 48),
            )

        painter.restore()

    def set_document(self, doc):
        self.set_explicit_points((), None)
        self.set_dynamics_points((), None)
        self.cancel_contour()
        self._overview_drag = None
        self.clear_selection()
        self.clear_instrument_selection()
        self._doc = doc

        self._tempo_curve = TempoCurve(
            doc.tempo_map if doc is not None else (),
            self._tempo_scale,
        )

        self._tempo_preview = None

        self._indexes = {}
        self._overview = {}
        self._dynamics = DynamicsIndex.from_document(doc)
        self._dynamics_preview = None
        self._playhead_tick = 0.0
        self._vertical_offset = 0
        self._staff_heights.clear()
        self._displayed = [True] * 16
        self._local_display_enabled = False

        if doc is None:
            self._viewport = TickViewport.fit(0)
            self._refresh_vertical_geometry()
            return

        total = 0

        if doc.measure_map is not None:
            total = doc.measure_map.total_ticks

        self._indexes = build_note_indexes(doc.notes)

        for index in self._indexes.values():
            if len(index.ends):
                total = max(total, int(index.ends.max()))

        self._viewport = TickViewport.fit(total)

        self._build_overview()
        self._refresh_vertical_geometry()

    def _build_overview(self):
        """Bound overview drawing cost independently of note count."""

        extent = self._viewport.total_ticks
        bins = self.OVERVIEW_BINS

        for channel, index in self._indexes.items():
            scale = bins / extent

            first = np.clip(
                np.floor(index.starts * scale).astype(int),
                0, bins - 1,
            )

            last = np.clip(
                np.ceil(index.ends * scale).astype(int),
                1, bins,
            )

            last = np.maximum(last, first + 1)

            # Difference-array accumulation avoids scanning
            # every occupied bin for every individual note.
            delta = np.zeros(bins + 1, dtype=np.int64)

            np.add.at(delta, first, 1)
            np.add.at(delta, last, -1)

            activity = np.cumsum(delta[:-1])
            activity.setflags(write=False)

            self._overview[channel] = activity

    def set_viewport(self, viewport):
        if viewport.total_ticks != self._viewport.total_ticks:
            raise ValueError("Viewport composition mismatch")

        self._viewport = viewport
        self.update()

    def set_playhead(self, sec, playing=False):
        if self._doc is None:
            self._playhead_tick = 0.0
        else:
            tick = seconds_to_tick(
                max(0.0, float(sec)),
                self._doc.tempo_map,
                self._doc.ticks_per_beat,
            )

            self._playhead_tick = min(
                self._viewport.total_ticks,
                max(0.0, float(tick)),
            )

        self.update()

    def set_channel_mix(self, visible, muted, solo):
        if any(len(flags) != 16 for flags in (
            visible, muted, solo
        )):
            raise ValueError("Expected sixteen channel flags")

        # Visibility affects presentation only.
        self._visible = list(visible)
        self._refresh_vertical_geometry()

    def _lane_name(self, channel):
        summary = self._doc.channels.get(channel)

        if summary is not None:
            name = summary.display_name
        else:
            name = (
                "Percussion" if channel == 9
                else "Unknown instrument"
            )

        return f"{channel + 1:02d}  {name}"

    def set_tempo_scale(self, scale):
        self._tempo_scale = scale

        if self.contour_active or self._point_drag is not None:
            self.update()
            return

        self._tempo_curve.set_scale(
            scale,
            (
                point.bpm
                for point in self._tempo_preview.samples
            )
            if self._tempo_preview is not None
            else (),
        )

        self.update()

    def set_tempo_preview(self, events):
        self._tempo_preview = (
            TempoCurve(
                events, self._tempo_scale
            )
            if events is not None
            else None
        )

        self.set_tempo_scale(
            self._tempo_scale
        )

    def tempo_rect(self):
        left = min(
            220.0 if self._compact_direct else 180.0, self.width() * 0.30
        )

        right = self.width() - 8.0

        return QRectF(
            left,
            self.RULER_BOTTOM + 8,
            max(0.0, right - left),
            self.TEMPO_HEIGHT - 16,
        )

    def tempo_at(self, x):
        rect = self.tempo_rect()

        if rect.width() <= 0:
            return None

        offset = min(
            rect.width(),
            max(0.0, x - rect.left()),
        )

        tick = self._viewport.x_to_tick(
            offset,
            rect.width(),
        )

        return (
            tick,
            self._tempo_curve.bpm_at(tick),
        )

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            if (
                self._doc is not None
                and self.tempo_rect().contains(
                    QPointF(event.pos())
                )
            ):
                result = self.tempo_at(
                    event.pos().x()
                )

                if result is not None:
                    tick, bpm = result

                    text = (
                        f"{bpm:.2f} BPM"
                        f" · Tick {tick:.2f}"
                    )

                    measure_map = self._doc.measure_map

                    if (
                        measure_map is not None
                        and measure_map.measures
                    ):
                        bar = (
                            measure_map.tick_to_bar(tick)
                            + 1
                        )

                        text = (
                            f"Bar {bar}"
                            f" · {text}"
                        )

                    QToolTip.showText(
                        event.globalPos(),
                        text,
                        self,
                    )

                    return True

        return super().event(event)

    def _paint_tempo_lane(self, painter, left, width):
        rect = self.tempo_rect()
        curve = self._tempo_curve

        if rect.width() <= 0:
            return

        painter.fillRect(
            QRectF(
                0,
                self.RULER_BOTTOM,
                left + width,
                self.TEMPO_HEIGHT,
            ),
            QColor("#131b21"),
        )

        painter.setPen(QColor("#d4e1e6"))

        painter.drawText(
            12,
            self.RULER_BOTTOM + 18,
            "Tempo",
        )

        painter.setPen(QColor("#8e9ca9"))

        painter.drawText(
            12,
            self.RULER_BOTTOM + 34,
            "BPM",
        )

        # The vertical scale is stable while
        # navigating horizontally.

        labels = curve.grid_labels()

        for bpm in labels:
            if not (
                curve.minimum
                <= bpm
                <= curve.maximum
            ):
                continue

            y = curve.bpm_to_y(
                bpm,
                rect.top(),
                rect.height(),
            )

            painter.setPen(
                QPen(QColor("#39454e"), 0.7)
            )

            painter.drawLine(
                QPointF(left, y),
                QPointF(left + width, y),
            )

            painter.setPen(
                QColor("#a5b5bf")
            )

            label = f"{bpm:g}"
            if self._compact_direct and bpm == labels[0] and len(labels) > 1 and abs(curve.bpm_to_y(labels[1], rect.top(), rect.height()) - y) < 13:
                continue

            painter.drawText(
                QRectF(
                    max(45.0, left - 46),
                    y - 7,
                    42,
                    14,
                ),
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignVCenter,
                label,
            )

        # Align measure and beat lines with
        # the existing musical ruler.

        if self._doc.measure_map is not None:
            markers = musical_markers(
                self._doc.measure_map,
                self._viewport.start,
                self._viewport.end,
            )

            last_x = -1000.0

            for marker in markers:
                x = left + self._viewport.tick_to_x(
                    float(marker.tick),
                    width,
                )

                if x - last_x < 12:
                    continue

                color = (
                    "#515a65"
                    if marker.is_measure
                    else "#343b44"
                )

                painter.setPen(
                    QPen(QColor(color), 0.7)
                )

                painter.drawLine(
                    QPointF(x, rect.top()),
                    QPointF(x, rect.bottom()),
                )

                last_x = x

        painter.save()

        painter.setClipRect(rect)

        points = curve.stepped_points(
            self._viewport.start,
            self._viewport.end,
        )

        path = QPainterPath()

        for index, point in enumerate(points):
            x = left + self._viewport.tick_to_x(
                point.tick,
                width,
            )

            y = curve.bpm_to_y(
                point.bpm,
                rect.top(),
                rect.height(),
            )

            if index == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)

        painter.setPen(
            QPen(QColor("#82c5c5"), 2.0)
        )

        painter.drawPath(path)

        if self._tempo_preview is not None:
            preview_path = QPainterPath()

            for index, point in enumerate(
                self._tempo_preview.stepped_points(
                    self._viewport.start,
                    self._viewport.end,
                )
            ):
                x = left + self._viewport.tick_to_x(
                    point.tick, width
                )

                y = curve.bpm_to_y(
                    point.bpm,
                    rect.top(),
                    rect.height(),
                )

                if index == 0:
                    preview_path.moveTo(x, y)
                else:
                    preview_path.lineTo(x, y)

            painter.setPen(
                QPen(QColor("#dfbc77"), 2.0)
            )

            painter.drawPath(preview_path)

        # Display actual tempo events, not
        # arbitrary interpolation handles.

        last_x = -1000.0

        for point in (() if self._point_mode else curve.visible_events(
            self._viewport.start, self._viewport.end,
        )):
            x = left + self._viewport.tick_to_x(
                point.tick,
                width,
            )

            if x - last_x < 7:
                continue

            y = curve.bpm_to_y(
                point.bpm,
                rect.top(),
                rect.height(),
            )

            painter.fillRect(
                QRectF(x - 2, y - 2, 4, 4),
                QColor("#82c5c5"),
            )

            last_x = x

        if self._point_mode:
            for point in self._explicit_points:
                if self._viewport.start <= point.tick <= self._viewport.end:
                    p = self._point_position(point)
                    painter.setPen(QPen(QColor("#dfbc77" if point == self._point_selected else "#82c5c5"), 2))
                    painter.drawEllipse(p, 4, 4)
        painter.restore()

    def _paint_playback_marker(
        self, painter, left, width, top, bottom
    ):
        tick = self._playhead_tick

        if self._viewport.start <= tick <= self._viewport.end:
            x = left + self._viewport.tick_to_x(
                tick,
                width,
            )

            painter.setPen(
                QPen(QColor("#e1e9f1"), 1.5)
            )

            painter.drawLine(
                int(x), int(top),
                int(x), int(bottom),
            )

    def paintEvent(self, event):
        painter = QPainter(self)

        try:
            self._paint(painter)
        finally:
            painter.end()

    def _paint(self, painter):
        painter.fillRect(self.rect(), QColor("#14171b"))

        channels = self.active_channels

        if self._doc is None:
            painter.setPen(QColor("#a5afbb"))

            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Load a MIDI file"
                if self._doc is None
                else "No visible note activity",
            )
            return

        left = min(220.0 if self._compact_direct else 180.0, self.width() * 0.30)
        right = self.width() - 8.0
        width = right - left

        if width <= 0:
            return

        overview = self.overview_rect()
        ruler_top = 88.0
        lanes_top = float(self.LANES_TOP)
        bottom = self.height() - self.BOTTOM_MARGIN

        if bottom <= lanes_top:
            return

        painter.setPen(QColor("#a5afbb"))
        painter.drawText(8, 17, "Whole composition")

        if self.available_channels:
            self._paint_overview(
                painter,
                overview,
                self.available_channels,
            )
        else:
            painter.fillRect(
                overview,
                QColor("#101318"),
            )

        self._paint_tempo_lane(
            painter,
            left,
            width,
        )

        if not channels:
            painter.setPen(QColor("#a5afbb"))

            painter.drawText(
                QRectF(
                    0,
                    lanes_top,
                    right,
                    bottom - lanes_top,
                ),
                Qt.AlignmentFlag.AlignCenter,
                "No staves displayed",
            )

            self._paint_grid(
                painter, left, width,
                ruler_top, lanes_top, bottom,
            )

            self._paint_passage_selection(
                painter, left, width,
                ruler_top, bottom,
            )

            self._paint_playback_marker(
                painter, left, width,
                ruler_top, bottom,
            )

            return

        lanes = self.lane_geometry()

        # Clip scrolling staff contents. The stationary
        # overview and ruler are outside this rectangle.
        painter.save()
        painter.setClipRect(
            QRectF(
                0,
                lanes_top,
                right,
                bottom - lanes_top,
            )
        )

        channel_positions = {
            channel: i
            for i, channel in enumerate(channels)
        }

        for channel, y, row_height in lanes:
            i = channel_positions[channel]

            painter.fillRect(
                QRectF(0, y, right, row_height),
                QColor(
                    "#20262d" if i % 2 == 0
                    else "#171d24"
                ),
            )

            if channel in self._selected_channels:
                painter.fillRect(
                    QRectF(
                        0, y, left, row_height
                    ),
                    QColor("#65563a"),
                )

            painter.fillRect(
                QRectF(
                    8,
                    y + 3,
                    4,
                    max(1, row_height - 6),
                ),
                QColor(CHANNEL_COLORS[channel]),
            )

            label = painter.fontMetrics().elidedText(
                self._lane_name(channel),
                Qt.TextElideMode.ElideRight,
                max(1, int(left - 53)),
            )

            painter.setPen(QColor("#cbd3dd"))

            painter.drawText(
                QRectF(
                    17, y, max(1, left - 51), row_height
                ),
                Qt.AlignmentFlag.AlignVCenter,
                label,
            )
            for value in (127, 64, 0):
                yy = y + 5 + max(1.0, row_height - 10) * (1-value/127)
                if self._compact_direct:
                    yy = min(y + row_height - 9, max(y + 9, yy))
                painter.drawText(QRectF(left-32, yy-7, 28, 14),
                                 Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                                 str(value))

        painter.restore()

        # Ruler and grid coordinates remain stationary.
        self._paint_grid(
            painter, left, width,
            ruler_top, lanes_top, bottom,
        )

        painter.save()
        painter.setClipRect(
            QRectF(
                left,
                lanes_top,
                width,
                bottom - lanes_top,
            )
        )

        for channel, y, row_height in lanes:
            self._paint_notes(
                painter,
                channel,
                QRectF(left, y, width, row_height),
            )

        painter.restore()

        self._paint_passage_selection(
            painter, left, width,
            ruler_top, bottom,
        )

        self._paint_playback_marker(
            painter, left, width,
            ruler_top, bottom,
        )

    def _paint_overview(self, painter, rect, channels):
        painter.fillRect(rect, QColor("#101318"))

        row = rect.height() / len(channels)
        bin_width = rect.width() / self.OVERVIEW_BINS

        painter.save()
        painter.setClipRect(rect)

        for i, channel in enumerate(channels):
            activity = self._overview[channel]
            color = QColor(CHANNEL_COLORS[channel])

            y = rect.top() + i * row

            for bin_index in np.flatnonzero(activity):
                painter.fillRect(
                    QRectF(
                        rect.left() + bin_index * bin_width,
                        y,
                        max(1.0, bin_width),
                        max(1.0, row - 1),
                    ),
                    color,
                )

        extent = self._viewport.total_ticks

        x = rect.left() + (
            self._viewport.start / extent
        ) * rect.width()

        w = (
            self._viewport.span / extent
        ) * rect.width()

        selection = QRectF(
            x, rect.top(), w, rect.height()
        )

        painter.fillRect(
            selection, QColor(140, 185, 230, 45)
        )

        painter.setPen(QPen(QColor("#8cbbed"), 1.5))
        painter.drawRect(selection)

        if self._selection is not None:
            start = (
                float(self._selection.start_tick)
                / extent
            )

            end = (
                float(self._selection.end_tick)
                / extent
            )

            painter.fillRect(
                QRectF(
                    rect.left() + start * rect.width(),
                    rect.top(),
                    max(
                        1.0,
                        (end - start) * rect.width(),
                    ),
                    rect.height(),
                ),
                QColor(213, 180, 107, 100),
            )

        play_x = rect.left() + (
            self._playhead_tick / extent
        ) * rect.width()

        painter.setPen(QPen(QColor("#e1e9f1"), 1))
        painter.drawLine(
            int(play_x), int(rect.top()),
            int(play_x), int(rect.bottom()),
        )

        painter.restore()

    def _paint_grid(
        self, painter, left, width,
        ruler_top, lanes_top, bottom,
    ):
        if self._doc.measure_map is None:
            return

        markers = musical_markers(
            self._doc.measure_map,
            self._viewport.start,
            self._viewport.end,
        )

        last_label = -1000.0
        last_beat = -1000.0
        last_measure_line = -1000.0

        for marker in markers:
            x = left + self._viewport.tick_to_x(
                float(marker.tick), width
            )

            if marker.is_measure:
                if x - last_measure_line >= 12:
                    painter.setPen(QColor("#515a65"))

                    painter.drawLine(
                        int(x), int(lanes_top),
                        int(x), int(bottom),
                    )

                    last_measure_line = x

                if x - last_label >= 34:
                    painter.setPen(QColor("#bdc7d3"))

                    painter.drawText(
                        int(x + 3),
                        int(ruler_top + 15),
                        str(marker.measure),
                    )

                    last_label = x

            elif x - last_beat >= 12:
                painter.setPen(QColor("#343b44"))

                painter.drawLine(
                    int(x), int(lanes_top),
                    int(x), int(bottom),
                )

                last_beat = x

    def set_dynamics_parameter(self, parameter):
        self.cancel_dynamics_stroke()
        if parameter not in ("velocity", "volume", "expression"):
            raise ValueError("Unknown dynamics parameter")
        self.dynamics_parameter = parameter
        self.update()

    def _paint_notes(self, painter, channel, rect):
        painter.save()
        painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        top = rect.top() + 5
        height = max(1.0, rect.height() - 10)
        bottom = top + height
        def y(value):
            return bottom - height * value / 127
        for value in (0, 64, 127):
            painter.setPen(QPen(QColor("#46515c"), 0.6))
            painter.drawLine(QPointF(rect.left(), y(value)),
                             QPointF(rect.right(), y(value)))
        color = QColor(CHANNEL_COLORS[channel])
        start, end = self._viewport.start, self._viewport.end
        def x(tick):
            return rect.left() + self._viewport.tick_to_x(tick, rect.width())
        def draw(index, color, bar_width):
            if self.dynamics_parameter == "velocity":
                if self._compact_direct and self._dp_token is not None and index is self._dynamics:
                    attacks = ((q.x(), p.value) for p,q in self._dp_markers(channel,rect))
                else:
                    attacks = ((x(tick), value) for tick,value in index.attacks(channel,start,end))
                for xpos, value in attacks:
                    painter.fillRect(QRectF(xpos-bar_width/2, y(value),
                                           bar_width, max(1.0, bottom-y(value))), color)
            else:
                points = index.steps(self.dynamics_parameter, channel, start, end)
                if points:
                    path = QPainterPath()
                    for i, (tick, value) in enumerate(points):
                        if i == 0:
                            path.moveTo(x(tick), y(value))
                        else:
                            path.lineTo(x(tick), y(value))
                    painter.setPen(QPen(color, 1.8))
                    painter.drawPath(path)
                else:
                    painter.setPen(QColor("#a5afbb"))
                    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter,
                                     "Controller state unavailable / ambiguous")
        preview = self._dynamics_preview
        if preview is not None and channel in preview[0]:
            original = QColor(color)
            original.setAlpha(125)
            draw(self._dynamics, original, 7)
            draw(preview[1], QColor("#dfbc77"), 4)
        else:
            draw(self._dynamics, color, 5)
        if self._dp_mode:
            for p,q in self._dp_markers(channel,rect):
                if not self._compact_direct or self.dynamics_parameter != "velocity" or p == self._dp_selected:
                    painter.fillRect(QRectF(q.x()-2.5,q.y()-2.5,5,5),QColor("#dfbc77" if p==self._dp_selected else "#e1e9f1"))
            if self._dp_preview is not None and self._dp_preview[0]==channel:
                _,tick,value = self._dp_preview
                painter.fillRect(QRectF(x(tick)-4,y(value)-4,8,8),QColor("#dfbc77"))
        stroke = self._dynamics_stroke
        if stroke is not None and channel in stroke[5] and stroke[-1]:
            points = sorted(stroke[-1].items())
            points = [(stroke[4].start_tick, points[0][1])] + points + [(stroke[4].end_tick, points[-1][1])]
            path = QPainterPath()
            for i,(tick,value) in enumerate(points):
                if i == 0:
                    path.moveTo(x(tick), y(value))
                else:
                    path.lineTo(x(tick), y(value))
            painter.setPen(QPen(QColor("#dfbc77"), 2.0))
            painter.drawPath(path)
        painter.restore()


class PerformanceViewport(QWidget):
    """Standalone Performance tab content."""

    viewport_changed = Signal()
    event_map_document_changed = Signal(object)
    dynamics_point_source_requested = Signal()
    dynamics_point_edit_requested = Signal(object)
    dynamics_draw_begin_requested = Signal()
    dynamics_preview_requested = Signal(object)
    dynamics_apply_requested = Signal()
    dynamics_cancel_requested = Signal()
    tempo_preview_requested = Signal(object)
    tempo_apply_requested = Signal()
    tempo_cancel_requested = Signal()
    contour_begin_requested = Signal()
    point_source_requested = Signal()
    point_edit_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        controls = QHBoxLayout()

        self.fit_button = QPushButton("Fit Composition")
        self.zoom_slider = QSlider(
            Qt.Orientation.Horizontal
        )

        self.zoom_slider.setRange(0, 80)
        self.zoom_slider.setValue(0)
        self.zoom_slider.setMaximumWidth(200)

        self.measure_combo = QComboBox()
        self.measure_combo.addItem("Fit", 0)

        for count in (1, 2, 4, 8, 16, 32):
            self.measure_combo.addItem(
                str(count), count
            )

        self.measure_combo.addItem("Custom", -1)
        self.measure_combo.setCurrentIndex(
            self.measure_combo.findData(8)
        )

        self.position_label = QLabel("")

        self.staves_button = QPushButton("Staves")
        self.staves_button.setCheckable(True)
        self.staves_button.setChecked(False)

        controls.addWidget(self.staves_button)
        controls.addWidget(self.fit_button)
        controls.addWidget(QLabel("Measures:"))
        controls.addWidget(self.measure_combo)
        controls.addWidget(self.position_label)
        controls.addWidget(QLabel("Staff height:"))

        self.staff_height_slider = QSlider(
            Qt.Orientation.Horizontal
        )

        self.staff_height_slider.setRange(36, 192)
        self.staff_height_slider.setValue(64)
        self.staff_height_slider.setSingleStep(4)
        self.staff_height_slider.setPageStep(16)
        self.staff_height_slider.setMaximumWidth(120)

        controls.addWidget(self.staff_height_slider)
        controls.addStretch(1)

        self.follow_playback_check = QCheckBox(
            "Follow Playback"
        )

        self.follow_playback_check.setChecked(True)

        self.tracking_combo = QComboBox()

        self.tracking_combo.addItem(
            "Centered", "centered"
        )

        self.tracking_combo.addItem(
            "Page", "page"
        )

        self.tracking_combo.addItem(
            "Stationary", "stationary"
        )

        controls.addWidget(
            self.follow_playback_check
        )

        controls.addWidget(self.tracking_combo)

        controls.addWidget(QLabel("Zoom"))
        controls.addWidget(self.zoom_slider)

        layout.addLayout(controls)

        self.canvas = PerformanceCanvas(self)

        self.canvas.navigation_started.connect(
            self._suspend_following
        )

        self.canvas.navigation_requested.connect(
            self._manual_viewport
        )

        selection_row = QHBoxLayout()

        self.selection_label = QLabel(
            "Selection: None"
        )

        self.clear_selection_button = QPushButton(
            "Clear Selection"
        )

        self.clear_selection_button.setEnabled(False)

        selection_row.addWidget(self.selection_label)

        selection_row.addWidget(
            self.clear_selection_button
        )

        selection_row.addStretch(1)

        selection_row.addWidget(QLabel("Snap:"))

        self.snap_combo = QComboBox()

        for title, mode in (
            ("Measure", SnapMode.MEASURE),
            ("Beat", SnapMode.BEAT),
            ("Subdivision", SnapMode.SUBDIVISION),
            ("Free", SnapMode.FREE),
        ):
            self.snap_combo.addItem(
                title, mode.value
            )

        selection_row.addWidget(self.snap_combo)

        self.subdivision_combo = QComboBox()

        for divisor in (2, 4, 8):
            self.subdivision_combo.addItem(
                f"1/{divisor} beat",
                divisor,
            )

        self.subdivision_combo.setEnabled(False)

        selection_row.addWidget(
            self.subdivision_combo
        )

        self.snap_combo.currentIndexChanged.connect(
            self._snapping_changed
        )

        self.subdivision_combo.currentIndexChanged.connect(
            self._snapping_changed
        )

        layout.addLayout(selection_row)

        self._tempo_edit_allowed = False
        self._tempo_plan_ready = False

        tempo_row = QHBoxLayout()

        tempo_row.addWidget(QLabel("Tempo:"))

        self.draw_contour_button = QPushButton(
            "Draw Contour"
        )

        self.draw_contour_button.setCheckable(True)
        self.draw_contour_button.setEnabled(False)

        self.draw_contour_button.setToolTip(
            "Select a passage, then draw in the tempo lane. "
            "Release to apply; Escape to cancel."
        )

        tempo_row.addWidget(
            self.draw_contour_button
        )

        self.tempo_operation = QComboBox()

        for label, value in (
            ("Set BPM", "set"),
            ("Scale %", "scale"),
            ("Ramp", "ramp"),
        ):
            self.tempo_operation.addItem(
                label, value
            )

        tempo_row.addWidget(
            self.tempo_operation
        )

        self.tempo_value = QDoubleSpinBox()
        self.tempo_value.setDecimals(1)
        self.tempo_value.setRange(
            MIN_BPM, MAX_BPM
        )
        self.tempo_value.setValue(120)
        self.tempo_value.setSuffix(" BPM")

        tempo_row.addWidget(self.tempo_value)

        self.tempo_end_value = QDoubleSpinBox()
        self.tempo_end_value.setDecimals(1)
        self.tempo_end_value.setRange(
            MIN_BPM, MAX_BPM
        )
        self.tempo_end_value.setValue(80)
        self.tempo_end_value.setSuffix(" BPM")
        self.tempo_end_value.hide()

        tempo_row.addWidget(
            self.tempo_end_value
        )

        self.tempo_preview_button = QPushButton(
            "Preview"
        )

        self.tempo_apply_button = QPushButton(
            "Apply"
        )

        self.tempo_cancel_button = QPushButton(
            "Cancel"
        )

        for button in (
            self.tempo_preview_button,
            self.tempo_apply_button,
            self.tempo_cancel_button,
        ):
            button.setEnabled(False)
            tempo_row.addWidget(button)

        self.tempo_status = QLabel(
            "Select a passage"
        )

        tempo_row.addWidget(self.tempo_status)
        tempo_row.addStretch(1)

        self.tempo_scale_combo = QComboBox()

        for label, value in (
            ("Standard", "standard"),
            ("Extended", "extended"),
            ("Fit Tempo", "fit"),
        ):
            self.tempo_scale_combo.addItem(
                label, value
            )

        tempo_row.addWidget(
            QLabel("BPM scale:")
        )

        tempo_row.addWidget(
            self.tempo_scale_combo
        )

        self.tempo_operation.currentIndexChanged.connect(
            self._tempo_operation_changed
        )

        self.tempo_value.valueChanged.connect(
            self._cancel_tempo_preview
        )

        self.tempo_end_value.valueChanged.connect(
            self._cancel_tempo_preview
        )

        self.tempo_preview_button.clicked.connect(
            self._request_tempo_preview
        )

        self.tempo_apply_button.clicked.connect(
            self.tempo_apply_requested.emit
        )

        self.tempo_cancel_button.clicked.connect(
            self._cancel_point_or_tempo
        )

        self.tempo_scale_combo.currentIndexChanged.connect(
            lambda _: self.canvas.set_tempo_scale(
                self.tempo_scale_combo.currentData()
            )
        )

        self.edit_points_button = QPushButton("Edit Points")
        self.edit_points_button.setCheckable(True)
        self.edit_points_button.setEnabled(False)
        tempo_row.insertWidget(2, self.edit_points_button)
        self.edit_points_button.toggled.connect(self._point_mode_changed)
        self.canvas.point_requested.connect(self.point_edit_requested.emit)
        self.canvas.point_cancelled.connect(self._cancel_tempo_preview)

        self.draw_contour_button.toggled.connect(
            self._draw_mode_changed
        )

        self.canvas.contour_started.connect(
            self._begin_draw_request
        )

        self.canvas.contour_changed.connect(
            self._preview_draw_request
        )

        self.canvas.contour_finished.connect(
            self._finish_draw_request
        )

        self.canvas.contour_cancelled.connect(
            self._cancel_tempo_preview
        )

        layout.addLayout(tempo_row)

        instrument_row = QHBoxLayout()
        instrument_row.addWidget(QLabel("Dynamics:"))
        self.dynamics_combo = QComboBox()
        for label, parameter in (("Note Velocity", "velocity"),
                                 ("Volume (CC7)", "volume"),
                                 ("Expression (CC11)", "expression")):
            self.dynamics_combo.addItem(label, parameter)
        self.dynamics_combo.currentIndexChanged.connect(
            lambda _: self.canvas.set_dynamics_parameter(self.dynamics_combo.currentData()))
        instrument_row.addWidget(self.dynamics_combo)

        self.instrument_selection_label = QLabel(
            "Edit instruments: None"
        )

        self.select_displayed_button = QPushButton(
            "Select Displayed"
        )

        self.clear_instruments_button = QPushButton(
            "Clear Instruments"
        )

        self.clear_instruments_button.setEnabled(False)

        instrument_row.addWidget(
            self.instrument_selection_label
        )

        instrument_row.addWidget(
            self.select_displayed_button
        )

        instrument_row.addWidget(
            self.clear_instruments_button
        )

        instrument_row.addWidget(QLabel("Whole channel:"))
        self.channel_down_button = QPushButton("−10%")
        self.channel_up_button = QPushButton("+10%")
        for button, percent in ((self.channel_down_button, 90),
                                (self.channel_up_button, 110)):
            button.setEnabled(False)
            button.setToolTip("Scale the displayed dynamics parameter across all notes/time in selected channels, ignoring passage selection. Undo reverses the edit.")
            button.clicked.connect(lambda checked=False, p=percent: self._scale_whole_channel(p))
            instrument_row.addWidget(button)
        instrument_row.addStretch(1)

        layout.addLayout(instrument_row)
        dynamics_row = QHBoxLayout()
        dynamics_row.addWidget(QLabel("Adjust dynamics:"))
        self.draw_dynamics_button = QPushButton("Draw Dynamics")
        self.draw_dynamics_button.setCheckable(True)
        self.draw_dynamics_button.setEnabled(False)
        dynamics_row.addWidget(self.draw_dynamics_button)
        self.edit_dynamics_points_button = QPushButton("Edit Dynamics Points")
        self.edit_dynamics_points_button.setCheckable(True)
        self.edit_dynamics_points_button.setEnabled(False)
        dynamics_row.addWidget(self.edit_dynamics_points_button)
        self.edit_dynamics_points_button.toggled.connect(self._dp_mode_changed)
        self.canvas.dynamics_point_requested.connect(self.dynamics_point_edit_requested.emit)
        self.draw_dynamics_button.toggled.connect(self._dynamics_draw_changed)
        self.canvas.dynamics_draw_started.connect(self._begin_dynamics_draw)
        self.canvas.dynamics_draw_finished.connect(self._finish_dynamics_draw)
        self.canvas.dynamics_draw_cancelled.connect(self._cancel_dynamics_preview)
        self.dynamics_operation = QComboBox()
        for label, key in (("Set", "set"), ("Scale %", "scale"), ("Offset", "offset"), ("Ramp", "ramp")):
            self.dynamics_operation.addItem(label, key)
        dynamics_row.addWidget(self.dynamics_operation)
        self.dynamics_value = QDoubleSpinBox()
        self.dynamics_final = QDoubleSpinBox()
        for spin in (self.dynamics_value, self.dynamics_final):
            spin.setDecimals(0)
            spin.setRange(1, 127)
            spin.setValue(80)
            dynamics_row.addWidget(spin)
        self.dynamics_final.hide()
        self.dynamics_preview_button = QPushButton("Preview")
        self.dynamics_apply_button = QPushButton("Apply")
        self.dynamics_cancel_button = QPushButton("Cancel")
        for button in (self.dynamics_preview_button, self.dynamics_apply_button, self.dynamics_cancel_button):
            button.setEnabled(False)
            dynamics_row.addWidget(button)
        self.dynamics_status = QLabel("Select passage and instruments")
        dynamics_row.addWidget(self.dynamics_status)
        dynamics_row.addStretch(1)
        layout.addLayout(dynamics_row)
        self._legacy_rows = (controls, selection_row, tempo_row, instrument_row, dynamics_row)
        self.dynamics_combo.currentIndexChanged.connect(self._dynamics_mode_changed)
        self.dynamics_operation.currentIndexChanged.connect(self._dynamics_mode_changed)
        self.dynamics_value.valueChanged.connect(self._cancel_dynamics_preview)
        self.dynamics_final.valueChanged.connect(self._cancel_dynamics_preview)
        self.canvas.instrument_selection_changed.connect(self._cancel_dynamics_preview)
        self.canvas.selection_changed.connect(self._cancel_dynamics_preview)
        self.dynamics_preview_button.clicked.connect(self._request_dynamics_preview)
        self.dynamics_apply_button.clicked.connect(self.dynamics_apply_requested.emit)
        self.dynamics_cancel_button.clicked.connect(self._cancel_dynamics_preview)


        self.select_displayed_button.clicked.connect(
            self.canvas.select_displayed_instruments
        )

        self.clear_instruments_button.clicked.connect(
            self.canvas.clear_instrument_selection
        )

        self.canvas.instrument_selection_changed.connect(
            self._refresh_instrument_selection
        )

        self.canvas.vertical_geometry_changed.connect(
            self._refresh_instrument_selection
        )

        self.canvas.selection_changed.connect(
            self._selection_changed
        )

        self.clear_selection_button.clicked.connect(
            self.canvas.clear_selection
        )

        self.vertical_scroll = QScrollBar(
            Qt.Orientation.Vertical
        )

        self.vertical_scroll.setRange(0, 0)
        self.vertical_scroll.setSingleStep(32)

        canvas_row = QHBoxLayout()
        canvas_row.setSpacing(2)

        self.staff_panel = QWidget(self)
        self.staff_panel.setMinimumWidth(190)
        self.staff_panel.setMaximumWidth(260)

        self._build_staff_panel()

        canvas_row.addWidget(self.staff_panel)
        canvas_row.addWidget(self.canvas, 1)
        canvas_row.addWidget(self.vertical_scroll)

        self.staff_panel.hide()

        self.staves_button.toggled.connect(
            self.staff_panel.setVisible
        )

        layout.addLayout(canvas_row, 1)

        self.vertical_scroll.valueChanged.connect(
            self.canvas.set_vertical_offset
        )

        self.canvas.vertical_offset_changed.connect(
            self._sync_vertical_value
        )

        self.canvas.vertical_geometry_changed.connect(
            self._sync_vertical_scroll
        )

        self.staff_height_slider.valueChanged.connect(
            self.canvas.set_staff_height
        )

        self.horizontal_scroll = QScrollBar(
            Qt.Orientation.Horizontal
        )
        self.horizontal_scroll.setRange(0, 0)

        layout.addWidget(self.horizontal_scroll)

        self.measure_combo.currentIndexChanged.connect(
            self._measure_count_changed
        )

        self.horizontal_scroll.valueChanged.connect(
            self._scroll_changed
        )

        self.fit_button.clicked.connect(self.fit_composition)
        self.zoom_slider.valueChanged.connect(self._zoom)

    def enable_compact_editor(self):
        """Present the same editing controls contextually in the live window."""
        if getattr(self, "_compact_ui", False):
            return
        self._compact_ui = True
        self.canvas._compact_direct = True
        layout = self.layout()
        self._compact_panels = []
        for row in self._legacy_rows:
            layout.removeItem(row)
            panel = QWidget(self)
            panel.setLayout(row)
            panel.hide()
            self._compact_panels.append(panel)
        controls, selection, tempo, instruments, dynamics = self._compact_panels
        self.compact_menu = QMenuBar(self)
        # This is an embedded editor menu, not the global macOS menu bar.
        self.compact_menu.setNativeMenuBar(False)
        layout.insertWidget(0, self.compact_menu)
        self.compact_submenus = tuple(
            QMenu(title, self.compact_menu)
            for title in ("Edit", "View", "Playback", "Settings")
        )
        for submenu in self.compact_submenus:
            self.compact_menu.addMenu(submenu)
        edit, view, playback, settings = self.compact_submenus
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.dynamics_combo)
        self.select_all_button = QPushButton("Select All")
        self.select_all_button.clicked.connect(self._toggle_all_staves)
        toolbar.addWidget(self.select_all_button)
        self.adjust_staff_button = QPushButton("Adjust Staff…")
        self.adjust_staff_button.clicked.connect(self._adjust_staff_dialog)
        toolbar.addWidget(self.adjust_staff_button)
        toolbar.addStretch(1)
        for label, delta in (("−", -5), ("+", 5)):
            button = QPushButton(label)
            button.setToolTip("Zoom out" if delta < 0 else "Zoom in")
            button.setFixedWidth(34)
            button.clicked.connect(lambda checked=False, d=delta: self.zoom_slider.setValue(self.zoom_slider.value()+d))
            toolbar.addWidget(button)
        self.fit_button.setText("Fit")
        self.fit_button.setFixedWidth(48)
        toolbar.addWidget(self.fit_button)
        layout.insertLayout(1, toolbar)
        self.dynamics_combo.show()
        self.fit_button.show()
        # Hidden legacy rows become optional contextual panels, not permanent toolbars.
        for i, panel in enumerate(self._compact_panels):
            layout.insertWidget(2+i, panel)
        for menu, title, panel in ((view,"Navigation and staff settings",controls),
                (settings,"Musical snapping",selection), (edit,"Transform tempo…",tempo),
                (edit,"Transform dynamics…",dynamics), (view,"Instrument selection details",instruments)):
            action = menu.addAction(title)
            action.triggered.connect(lambda checked=False, p=panel: self._show_compact_panel(p))
        edit.addAction("Adjust Entire Staff…", self._adjust_staff_dialog)
        edit.addAction("Select All Staves", lambda: self.canvas.set_selected_channels(self.canvas.available_channels))
        edit.addAction("Deselect All", self.canvas.clear_instrument_selection)
        edit.addAction("Clear Passage", self.canvas.clear_selection)
        edit.addAction("Close contextual controls", lambda: self._show_compact_panel(None))
        for panel in self._compact_panels:
            close = QPushButton("Close", panel)
            close.clicked.connect(lambda checked=False: self._show_compact_panel(None))
            panel.layout().addWidget(close)
        view.addAction("Visible Staves…", lambda: self.staves_button.setChecked(not self.staves_button.isChecked()))
        view.addAction("Fit Composition", self.fit_composition)
        view.addAction("Fit Staves to Window", self._fit_staves_to_window)
        self.canvas.staff_context_requested.connect(self._staff_context_menu)
        playback.addAction("Follow Playback", lambda: self.follow_playback_check.setChecked(not self.follow_playback_check.isChecked()))
        # Preserve original status sources for compatibility, but show one line.
        self.compact_status = QLabel(self)
        self.compact_status.setWordWrap(False)
        layout.addWidget(self.compact_status)
        self._refresh_compact_status()
        self.staff_height_slider.setValue(100)
        self.edit_points_button.hide()
        self.edit_dynamics_points_button.hide()
        self._active_compact_panel = None
        self._sync_direct_tools()

    def _refresh_compact_status(self):
        if not hasattr(self, "compact_status"):
            return
        parts = [self.selection_label.text(), self.instrument_selection_label.text()]
        idle = {"Ready", "Select a passage", "Select or insert a tempo point", "Select dynamics point", "Select passage and instruments", ""}
        for label in (self.tempo_status, self.dynamics_status):
            message = label.text()
            if message not in idle:
                parts.append(message)
        self.compact_status.setText("  ·  ".join(dict.fromkeys(parts)))

    def _fit_staves_to_window(self):
        count = len(self.canvas.active_channels)
        if count:
            height = self.canvas.available_lane_height() // count
            self.staff_height_slider.setValue(max(36, min(192, height)))
            self.canvas.set_staff_height(self.staff_height_slider.value())
            self.canvas.set_vertical_offset(0)

    def _staff_context_menu(self, position):
        menu = QMenu(self)
        action = menu.addAction("Adjust Entire Staff…", self._adjust_staff_dialog)
        action.setEnabled(self.adjust_staff_button.isEnabled())
        menu.exec(position)

    def _toggle_all_staves(self):
        canvas = self.canvas
        canvas.set_selected_channels(() if set(canvas.selected_channels) == set(canvas.available_channels) else canvas.available_channels)

    def _adjust_staff_dialog(self):
        if not self._tempo_edit_allowed or not self.canvas.selected_channels:
            return
        text, ok = QInputDialog.getText(self, "Adjust Entire Staff", "Scale: enter 110% or 1.10 to increase by 10%", text="100%")
        if not ok:
            return
        try:
            text = text.strip()
            percent = float(text[:-1]) if text.endswith("%") else 100 * float(text)
            if not 0 <= percent <= 1000:
                raise ValueError()
        except ValueError:
            self.dynamics_status.setText("Enter a scale between 0% and 1000%")
            self._refresh_compact_status()
            return
        self._scale_whole_channel(percent)

    def _show_compact_panel(self, panel):
        if panel is self._active_compact_panel:
            panel = None
        self._cancel_tempo_preview()
        self._cancel_dynamics_preview()
        self.draw_contour_button.setChecked(False)
        self.draw_dynamics_button.setChecked(False)
        self._active_compact_panel = panel
        for candidate in self._compact_panels:
            candidate.setVisible(candidate is panel)
        self._sync_direct_tools()

    def _sync_direct_tools(self):
        panel = getattr(self, "_active_compact_panel", None)
        allowed = self._tempo_edit_allowed and self.canvas._doc is not None
        tempo = allowed and panel is not self._compact_panels[2]
        dynamics = allowed and panel is not self._compact_panels[4]
        self.edit_points_button.setChecked(bool(tempo))
        self.edit_dynamics_points_button.setChecked(bool(dynamics))
        if tempo and self.canvas._point_token is None:
            self.point_source_requested.emit()
        if dynamics and self.canvas._dp_token is None:
            self.dynamics_point_source_requested.emit()
        self._update_dynamics_buttons()

    def _suspend_following(self):
        self.follow_playback_check.setChecked(
            False
        )

    def _manual_viewport(self, viewport):
        self._suspend_following()

        self._set_combo(
            0 if viewport.span == viewport.total_ticks
            else -1
        )

        self._apply_viewport(viewport)

    def _follow_playhead(self):
        if not self.follow_playback_check.isChecked():
            return

        if self.canvas._selection_anchor is not None:
            return

        if self.canvas._overview_drag is not None:
            return

        mode = self.tracking_combo.currentData()

        if mode == "stationary":
            return

        view = self.canvas.viewport

        if view.span >= view.total_ticks:
            return

        tick = self.canvas._playhead_tick

        if mode == "centered":
            target_start = (
                tick - view.span / 2
            )

        elif mode == "page":
            if view.start <= tick < view.end:
                return

            target_start = (
                int(tick / view.span)
                * view.span
            )

        else:
            return

        start = min(
            max(0.0, target_start),
            view.total_ticks - view.span,
        )

        # Avoid repeated subpixel viewport updates.
        if abs(start - view.start) < 0.5:
            return

        candidate = TickViewport(
            start,
            min(
                view.total_ticks,
                start + view.span,
            ),
            view.total_ticks,
        )

        # Continuous tracking preserves tick span
        # rather than forcing measure-aligned paging.
        self._set_combo(-1)
        self._apply_viewport(candidate)

    def _cancel_point_or_tempo(self):
        self.canvas._point_drag = None
        self._cancel_tempo_preview()

    def _point_mode_changed(self, enabled):
        if enabled:
            self.draw_contour_button.setChecked(False)
        self.canvas._point_mode = bool(enabled)
        self.canvas.set_explicit_points((), None)
        self._cancel_tempo_preview()
        self._update_tempo_buttons()
        if enabled and self._tempo_edit_allowed:
            self.point_source_requested.emit()

    def _draw_mode_changed(self, enabled):
        if enabled:
            self.edit_points_button.setChecked(False)
        self._cancel_tempo_preview()

        self.canvas.set_contour_enabled(
            enabled
            and self._tempo_edit_allowed
            and self.canvas.selection is not None
        )

        self._update_tempo_buttons()

        if enabled:
            self.tempo_status.setText(
                "Draw within selected passage"
            )
            self._refresh_compact_status()

    def _begin_draw_request(self):
        self._cancel_tempo_preview()

        self.contour_begin_requested.emit()

    def _preview_draw_request(self, points):
        if not self._tempo_edit_allowed:
            self.canvas.cancel_contour()
            return

        self.tempo_preview_requested.emit((
            self.canvas.selection,
            "contour",
            points,
            None,
        ))

    def _finish_draw_request(self, points):
        if not self._tempo_edit_allowed:
            self._cancel_tempo_preview()
            return

        self._preview_draw_request(points)

        if self._tempo_plan_ready:
            self.tempo_apply_requested.emit()

        self.canvas.set_tempo_scale(
            self.canvas._tempo_scale
        )

    def _tempo_operation_changed(self, *_):
        mode = self.tempo_operation.currentData()

        self.tempo_value.blockSignals(True)

        if mode == "scale":
            self.tempo_value.setRange(1, 1000)
            self.tempo_value.setSuffix(" %")
            self.tempo_value.setValue(100)
        else:
            self.tempo_value.setRange(
                MIN_BPM, MAX_BPM
            )
            self.tempo_value.setSuffix(" BPM")
            self.tempo_value.setValue(120)

        self.tempo_value.blockSignals(False)

        self.tempo_end_value.setVisible(
            mode == "ramp"
        )

        self._cancel_tempo_preview()

    def _dynamics_mode_changed(self, *_):
        mode = self.dynamics_operation.currentData()
        minimum = 1 if self.dynamics_combo.currentData() == "velocity" else 0
        self.dynamics_value.blockSignals(True)
        self.dynamics_final.blockSignals(True)
        self.dynamics_value.setSuffix(" %" if mode == "scale" else "")
        self.dynamics_value.setRange(*( (0, 1000) if mode == "scale" else (-127, 127) if mode == "offset" else (minimum, 127)))
        self.dynamics_value.setValue(100 if mode == "scale" else 0 if mode == "offset" else 80)
        self.dynamics_final.setRange(minimum, 127)
        self.dynamics_final.setVisible(mode == "ramp")
        self.dynamics_value.blockSignals(False)
        self.dynamics_final.blockSignals(False)
        self._cancel_dynamics_preview()
        if self.edit_dynamics_points_button.isChecked():
            self.canvas.set_dynamics_points((),None)
            self.dynamics_point_source_requested.emit()

    def _dp_mode_changed(self, enabled):
        if enabled:
            self.draw_dynamics_button.setChecked(False)
        self._cancel_dynamics_preview()
        self.canvas._dp_mode = bool(enabled)
        self.canvas.set_dynamics_points((),None)
        if enabled and self._tempo_edit_allowed:
            self.dynamics_point_source_requested.emit()
        self._update_dynamics_buttons()

    def _dynamics_draw_changed(self, enabled):
        if enabled:
            self.edit_dynamics_points_button.setChecked(False)
        self._cancel_dynamics_preview()
        self.canvas._dynamics_draw = bool(enabled and self.draw_dynamics_button.isEnabled())

    def _begin_dynamics_draw(self):
        self._cancel_dynamics_preview()
        self.dynamics_draw_begin_requested.emit()

    def _finish_dynamics_draw(self, points):
        self.dynamics_preview_requested.emit((self.canvas.selection, self.canvas.selected_channels,
            self.canvas.dynamics_parameter, "contour", points, None))
        if self.canvas._dynamics_preview is not None and self._tempo_edit_allowed:
            self.dynamics_apply_requested.emit()

    def _scale_whole_channel(self, percent):
        if (not self._tempo_edit_allowed or self.canvas._doc is None
                or not self.canvas.selected_channels):
            return
        # Explicit quick action: abandon any pending dynamics preview or mode.
        self.draw_dynamics_button.setChecked(False)
        self.edit_dynamics_points_button.setChecked(False)
        self._cancel_dynamics_preview()
        self.dynamics_preview_requested.emit((self.canvas.selection,
            self.canvas.selected_channels, self.canvas.dynamics_parameter,
            "scale_all", percent, None))
        if self.canvas._dynamics_preview is not None:
            self.dynamics_apply_requested.emit()
        if getattr(self, "_compact_ui", False):
            self._sync_direct_tools()

    def _update_dynamics_buttons(self):
        if not hasattr(self, "dynamics_preview_button"):
            return
        available = bool(self._tempo_edit_allowed and self.canvas.selection is not None and self.canvas.selected_channels)
        ready = self.canvas._dynamics_preview is not None
        quick = bool(self._tempo_edit_allowed and self.canvas._doc is not None
                     and self.canvas.selected_channels)
        self.channel_down_button.setEnabled(quick)
        self.channel_up_button.setEnabled(quick)
        if hasattr(self, "adjust_staff_button"):
            self.adjust_staff_button.setEnabled(quick)
        self.edit_dynamics_points_button.setEnabled(self._tempo_edit_allowed and self.canvas._doc is not None)
        if not self.edit_dynamics_points_button.isEnabled():
            self.edit_dynamics_points_button.setChecked(False)
        self.draw_dynamics_button.setEnabled(available)
        if not available:
            self.draw_dynamics_button.setChecked(False)
        self.canvas._dynamics_draw = available and self.draw_dynamics_button.isChecked()
        self.dynamics_preview_button.setEnabled(available and not self.canvas._dynamics_draw and not self.canvas._dp_mode)
        self.dynamics_apply_button.setEnabled(available and ready)
        self.dynamics_cancel_button.setEnabled(ready)

    def set_dynamics_preview(self, preview, message):
        self.canvas._dynamics_preview = preview
        self.canvas.update()
        self.dynamics_status.setText(message)
        self._refresh_compact_status()
        self._update_dynamics_buttons()

    def _cancel_dynamics_preview(self, *_):
        self.canvas.cancel_dynamics_stroke()
        self.set_dynamics_preview(None, "Select passage and instruments" if not self.canvas.selection or not self.canvas.selected_channels else "Ready")
        self.dynamics_cancel_requested.emit()

    def _request_dynamics_preview(self):
        if not self.dynamics_preview_button.isEnabled():
            return
        self.dynamics_preview_requested.emit((self.canvas.selection, self.canvas.selected_channels,
            self.dynamics_combo.currentData(), self.dynamics_operation.currentData(),
            self.dynamics_value.value(), self.dynamics_final.value()))

    def set_tempo_edit_allowed(self, allowed):
        self._tempo_edit_allowed = bool(allowed)
        if hasattr(self, "dynamics_preview_button"):
            if not allowed:
                self._cancel_dynamics_preview()
            self._update_dynamics_buttons()

        if not allowed:
            self.canvas.cancel_contour()
            self.draw_contour_button.setChecked(False)
            self.edit_points_button.setChecked(False)
            self._cancel_tempo_preview()

        self._update_tempo_buttons()
        if getattr(self, "_compact_ui", False):
            self._sync_direct_tools()

    def _update_tempo_buttons(self):
        available = (
            self._tempo_edit_allowed
            and self.canvas.selection is not None
        )

        self.edit_points_button.setEnabled(self._tempo_edit_allowed and self.canvas._doc is not None)
        point_mode = self.edit_points_button.isChecked()
        self.draw_contour_button.setEnabled(available)


        drawing = (
            available
            and self.draw_contour_button.isChecked()
        )

        self.canvas.set_contour_enabled(drawing)

        self.tempo_preview_button.setEnabled(
            available and not drawing and not point_mode
        )

        self.tempo_apply_button.setEnabled(
            available
            and not drawing and not point_mode
            and self._tempo_plan_ready
        )

        self.tempo_cancel_button.setEnabled(
            self._tempo_plan_ready
        )

    def set_tempo_preview(self, events, message):
        self.canvas.set_tempo_preview(events)

        self._tempo_plan_ready = (
            events is not None
        )

        self.tempo_status.setText(message)
        self._refresh_compact_status()

        self._update_tempo_buttons()

    def _cancel_tempo_preview(self, *_):
        self.canvas.cancel_contour()

        self.set_tempo_preview(
            None,
            (
                "Select a passage"
                if self.canvas.selection is None
                else "Ready"
            ),
        )

        self.tempo_cancel_requested.emit()

    def _request_tempo_preview(self):
        if (
            not self._tempo_edit_allowed
            or self.canvas.selection is None
        ):
            return

        self.tempo_preview_requested.emit((
            self.canvas.selection,
            self.tempo_operation.currentData(),
            self.tempo_value.value(),
            self.tempo_end_value.value(),
        ))

    def _snapping_changed(self, index):
        mode = SnapMode(
            self.snap_combo.currentData()
        )

        subdivision = int(
            self.subdivision_combo.currentData()
        )

        self.subdivision_combo.setEnabled(
            mode == SnapMode.SUBDIVISION
        )

        self.canvas.set_snapping(
            mode, subdivision
        )

    def _refresh_instrument_selection(self, *_):
        selected = self.canvas.selected_channels
        hidden = self.canvas.hidden_selected_channels

        if not selected:
            label = "Edit instruments: None"
        else:
            label = (
                f"Edit instruments: "
                f"{len(selected)} selected"
            )

            if hidden:
                label += f" ({len(hidden)} hidden)"

        self.instrument_selection_label.setText(
            label
        )
        self._refresh_compact_status()

        self.instrument_selection_label.setToolTip(
            "\\n".join(
                self.canvas._lane_name(channel)
                + (
                    " (hidden)"
                    if channel in hidden
                    else ""
                )
                for channel in selected
            )
        )

        self.clear_instruments_button.setEnabled(
            bool(selected)
        )

        self.select_displayed_button.setEnabled(
            bool(self.canvas.active_channels)
        )

    def _selection_changed(self, selection):
        self.canvas.cancel_contour()
        self._cancel_tempo_preview()
        if selection is None:
            self.selection_label.setText(
                "Selection: None"
            )
            self._refresh_compact_status()

            self.clear_selection_button.setEnabled(False)

        else:
            self.selection_label.setText(
                f"Selection: {selection.label}"
            )
            self._refresh_compact_status()

            self.clear_selection_button.setEnabled(True)

    def _build_staff_panel(self):
        layout = QVBoxLayout(self.staff_panel)
        layout.setContentsMargins(4, 4, 4, 4)

        layout.addWidget(QLabel("Display staves"))

        buttons = QHBoxLayout()

        self.show_all_button = QPushButton("All")
        self.show_none_button = QPushButton("None")

        buttons.addWidget(self.show_all_button)
        buttons.addWidget(self.show_none_button)

        layout.addLayout(buttons)

        self.follow_visibility_button = QPushButton(
            "Follow main window"
        )

        layout.addWidget(
            self.follow_visibility_button
        )

        layout.addWidget(QLabel("Instrument family:"))

        self.family_combo = QComboBox()
        self.family_combo.addItem("Choose family", None)

        layout.addWidget(self.family_combo)

        self.staff_scroll = QScrollArea()
        self.staff_scroll.setWidgetResizable(True)

        self.staff_checklist = QWidget()
        self.staff_checklist_layout = QVBoxLayout(
            self.staff_checklist
        )

        self.staff_checklist_layout.setContentsMargins(
            2, 2, 2, 2
        )

        self.staff_checklist_layout.setSpacing(3)

        self.staff_scroll.setWidget(
            self.staff_checklist
        )

        layout.addWidget(self.staff_scroll, 1)

        self._staff_checks = {}
        self._staff_families = {}

        self.show_all_button.clicked.connect(
            self.show_all_staves
        )

        self.show_none_button.clicked.connect(
            self.show_no_staves
        )

        self.follow_visibility_button.clicked.connect(
            self._follow_main_visibility
        )

        self.family_combo.currentIndexChanged.connect(
            self._family_selected
        )

    def _instrument_family(self, channel):
        if channel == 9:
            return "Percussion"

        doc = self.canvas._doc

        if doc is None:
            return "Other"

        summary = doc.channels.get(channel)

        if summary is None:
            return "Other"

        family = str(
            getattr(summary, "family", "") or ""
        ).strip()

        # Preserve the application's instrument
        # classification. Combine Reed and Pipe
        # into the useful orchestral Woodwinds group.
        aliases = {
            "reed": "Woodwinds",
            "reeds": "Woodwinds",
            "pipe": "Woodwinds",
            "pipes": "Woodwinds",
            "woodwind": "Woodwinds",
            "woodwinds": "Woodwinds",
            "strings": "Strings",
            "string": "Strings",
            "brass": "Brass",
            "percussive": "Percussion",
            "percussion": "Percussion",
        }

        return aliases.get(
            family.casefold(),
            family or "Other",
        )

    def _rebuild_staff_checklist(self):
        while self.staff_checklist_layout.count():
            item = self.staff_checklist_layout.takeAt(0)
            widget = item.widget()

            if widget is not None:
                widget.hide()
                widget.deleteLater()

        self._staff_checks.clear()
        self._staff_families.clear()

        for channel in self.canvas.available_channels:
            check = QCheckBox(
                self.canvas._lane_name(channel)
            )

            check.setToolTip(
                f"Display MIDI channel {channel + 1}"
            )

            check.setChecked(
                channel in self.canvas.active_channels
            )

            check.toggled.connect(
                self._staff_check_changed
            )

            self.staff_checklist_layout.addWidget(
                check
            )

            self._staff_checks[channel] = check

            family = self._instrument_family(channel)

            self._staff_families.setdefault(
                family, []
            ).append(channel)

        self.staff_checklist_layout.addStretch(1)

        previous = self.family_combo.blockSignals(
            True
        )

        try:
            self.family_combo.clear()

            self.family_combo.addItem(
                "Choose family", None
            )

            for family in sorted(self._staff_families):
                self.family_combo.addItem(
                    family, family
                )

        finally:
            self.family_combo.blockSignals(previous)

    def _sync_staff_checks(self):
        displayed = set(self.canvas.active_channels)

        for channel, check in self._staff_checks.items():
            previous = check.blockSignals(True)

            try:
                check.setChecked(
                    channel in displayed
                )
            finally:
                check.blockSignals(previous)

    def _clear_family_selection(self):
        previous = self.family_combo.blockSignals(
            True
        )

        try:
            self.family_combo.setCurrentIndex(0)
        finally:
            self.family_combo.blockSignals(previous)

    def _staff_check_changed(self, checked):
        displayed = [
            channel
            for channel, check in self._staff_checks.items()
            if check.isChecked()
        ]

        self.canvas.set_displayed_channels(displayed)
        self._clear_family_selection()

    def show_all_staves(self):
        self.canvas.set_displayed_channels(
            self.canvas.available_channels
        )

        self._sync_staff_checks()
        self._clear_family_selection()

    def show_no_staves(self):
        self.canvas.set_displayed_channels(())
        self._sync_staff_checks()
        self._clear_family_selection()

    def _family_selected(self, index):
        family = self.family_combo.currentData()

        if family is None:
            return

        self.canvas.set_displayed_channels(
            self._staff_families.get(family, ())
        )

        self._sync_staff_checks()

    def _follow_main_visibility(self):
        self.canvas.follow_main_visibility()
        self._sync_staff_checks()
        self._clear_family_selection()

    def _sync_vertical_value(self, value):
        previous = self.vertical_scroll.blockSignals(
            True
        )

        try:
            self.vertical_scroll.setValue(value)
        finally:
            self.vertical_scroll.blockSignals(previous)

    def _sync_vertical_scroll(self):
        maximum = self.canvas.maximum_vertical_offset()

        previous = self.vertical_scroll.blockSignals(
            True
        )

        try:
            self.vertical_scroll.setRange(
                0, maximum
            )

            self.vertical_scroll.setPageStep(
                max(
                    1,
                    self.canvas.available_lane_height(),
                )
            )

            self.vertical_scroll.setValue(
                self.canvas.vertical_offset
            )

            self.vertical_scroll.setEnabled(
                maximum > 0
            )

        finally:
            self.vertical_scroll.blockSignals(previous)

    def _set_combo(self, count):
        previous = self.measure_combo.blockSignals(True)

        try:
            self.measure_combo.setCurrentIndex(
                self.measure_combo.findData(count)
            )
        finally:
            self.measure_combo.blockSignals(previous)

    def _sync_slider(self):
        view = self.canvas.viewport

        from math import log2

        value = round(
            10 * log2(view.total_ticks / view.span)
        )

        previous = self.zoom_slider.blockSignals(True)

        try:
            self.zoom_slider.setValue(value)
        finally:
            self.zoom_slider.blockSignals(previous)

    def _measure_map(self):
        doc = self.canvas._doc

        return (
            None if doc is None
            else doc.measure_map
        )

    def _first_measure(self):
        mm = self._measure_map()

        if mm is None or not mm.measures:
            return 0

        return mm.tick_to_bar(
            self.canvas.viewport.start
        )

    def _apply_viewport(self, viewport):
        self.canvas.set_viewport(viewport)
        self._sync_slider()
        self._sync_scroll()
        self.viewport_changed.emit()

    def refresh_document(self, doc):
        """Replace an edited revision, retaining workspace state.

        This is distinct from loading a new composition.
        Active mouse gestures are not retained.
        """

        canvas = self.canvas

        previous_view = canvas.viewport
        previous_count = self.measure_combo.currentData()

        selection = canvas.selection

        if canvas._selection_anchor is not None:
            selection = canvas._selection_before_drag

        selected = set(canvas.selected_channels)

        local_display = canvas._local_display_enabled

        displayed = {
            channel
            for channel in canvas.available_channels
            if canvas._displayed[channel]
        }

        heights = dict(canvas._staff_heights)
        vertical_offset = canvas.vertical_offset

        following = self.follow_playback_check.isChecked()

        old_map = self._measure_map()

        self.set_document(doc)

        if doc is None:
            return

        available = set(canvas.available_channels)

        if local_display:
            canvas.set_displayed_channels(
                displayed & available
            )
        else:
            canvas.follow_main_visibility()

        canvas.set_selected_channels(
            selected & available
        )

        for channel, height in heights.items():
            if channel in available:
                canvas.set_channel_height(
                    channel, height
                )

        self._sync_staff_checks()

        new_map = self._measure_map()

        # Retain passage selection only if the
        # underlying musical coordinate system
        # has not changed.

        compatible = (
            old_map is not None
            and new_map is not None
            and old_map.ticks_per_beat
                == new_map.ticks_per_beat
            and old_map.measures
                == new_map.measures
        )

        if (
            compatible
            and selection is not None
            and selection.end_tick
                <= new_map.total_ticks
        ):
            canvas._set_selection(selection)

        extent = canvas.viewport.total_ticks

        if previous_count == 0:
            candidate = TickViewport.fit(extent)
            count = 0

        elif compatible:
            span = min(
                previous_view.span,
                extent,
            )

            start = min(
                max(0.0, previous_view.start),
                extent - span,
            )

            candidate = TickViewport(
                start,
                start + span,
                extent,
            )

            count = previous_count

        else:
            candidate = canvas.viewport
            count = self.measure_combo.currentData()

        self._set_combo(count)
        self._apply_viewport(candidate)

        canvas.set_vertical_offset(
            vertical_offset
        )

        self._sync_vertical_scroll()

        self.follow_playback_check.setChecked(
            following
        )

    def set_document(self, doc):
        self.canvas.set_document(doc)
        self.event_map_document_changed.emit(doc)
        self._cancel_dynamics_preview()
        if doc is not None and self.edit_dynamics_points_button.isChecked() and self._tempo_edit_allowed:
            self.dynamics_point_source_requested.emit()
        self._cancel_tempo_preview()
        if doc is not None and self.edit_points_button.isChecked() and self._tempo_edit_allowed:
            self.point_source_requested.emit()
        self._rebuild_staff_checklist()

        if doc is None:
            self._set_combo(0)
            self._sync_slider()
            self._sync_scroll()
            return

        self._set_combo(8)
        self._show_measures(0, 8)

    def fit_composition(self):
        self._suspend_following()
        self._set_combo(0)

        self._apply_viewport(
            TickViewport.fit(
                self.canvas.viewport.total_ticks
            )
        )

    def _show_measures(self, first, count):
        mm = self._measure_map()

        if mm is None or not mm.measures:
            self._sync_scroll()
            return

        self._apply_viewport(
            measure_viewport(
                mm,
                first,
                count,
                self.canvas.viewport.total_ticks,
            )
        )

    def _measure_count_changed(self, index):
        self._suspend_following()

        count = self.measure_combo.currentData()

        if count == 0:
            self.fit_composition()

        elif count is not None and count > 0:
            self._show_measures(
                self._first_measure(), count
            )

        else:
            self._sync_scroll()

    def _sync_scroll(self):
        view = self.canvas.viewport
        mm = self._measure_map()
        count = self.measure_combo.currentData()

        previous = self.horizontal_scroll.blockSignals(
            True
        )

        try:
            if (
                mm is not None
                and mm.measures
                and count is not None
                and count > 0
            ):
                maximum = max(
                    0, len(mm.measures) - count
                )

                first = self._first_measure()

                self.horizontal_scroll.setRange(
                    0, maximum
                )

                self.horizontal_scroll.setPageStep(
                    count
                )

                self.horizontal_scroll.setSingleStep(1)

                self.horizontal_scroll.setValue(first)

            else:
                # Custom zoom uses normalized tick
                # coordinates to avoid integer overflow.
                maximum = (
                    100000 if view.span < view.total_ticks
                    else 0
                )

                self.horizontal_scroll.setRange(
                    0, maximum
                )

                self.horizontal_scroll.setPageStep(
                    max(
                        1,
                        round(
                            100000 * view.span
                            / view.total_ticks
                        ),
                    )
                )

                self.horizontal_scroll.setSingleStep(
                    100
                )

                remaining = (
                    view.total_ticks - view.span
                )

                value = (
                    round(
                        100000 * view.start / remaining
                    )
                    if remaining > 0
                    else 0
                )

                self.horizontal_scroll.setValue(value)

        finally:
            self.horizontal_scroll.blockSignals(
                previous
            )

        self.horizontal_scroll.setEnabled(
            self.horizontal_scroll.maximum() > 0
        )

        self._update_position_label()

    def _update_position_label(self):
        mm = self._measure_map()

        if mm is None or not mm.measures:
            self.position_label.clear()
            return

        view = self.canvas.viewport

        from bisect import bisect_left

        first = self._first_measure()

        starts = [
            m.start_tick for m in mm.measures
        ]

        last = max(
            first,
            bisect_left(starts, view.end) - 1,
        )

        last = min(last, len(starts) - 1)

        self.position_label.setText(
            f"Bars {first + 1}–{last + 1}"
            f" / {len(starts)}"
        )

    def _scroll_changed(self, value):
        self._suspend_following()

        count = self.measure_combo.currentData()

        if count is not None and count > 0:
            self._show_measures(value, count)
            return

        view = self.canvas.viewport

        remaining = (
            view.total_ticks - view.span
        )

        if remaining <= 0:
            return

        start = remaining * value / 100000

        self._apply_viewport(
            TickViewport(
                start,
                start + view.span,
                view.total_ticks,
            )
        )

    def _zoom(self, value):
        self._suspend_following()

        old = self.canvas.viewport

        if value == 0:
            self.fit_composition()
            return

        self._set_combo(-1)

        factor = 2.0 ** (value / 10.0)
        center = (old.start + old.end) / 2.0

        span = max(
            1.0,
            old.total_ticks / factor,
        )

        start = min(
            max(0.0, center - span / 2),
            old.total_ticks - span,
        )

        self._apply_viewport(
            TickViewport(
                start,
                start + span,
                old.total_ticks,
            )
        )

    def set_playhead(self, sec, playing=False):
        self.canvas.set_playhead(sec, playing)

        if playing and self.isVisible():
            self._follow_playhead()

    def set_channel_mix(self, visible, muted, solo):
        self.canvas.set_channel_mix(
            visible, muted, solo
        )
        self._sync_staff_checks()

    def set_diagnostics(self, diagnostics):
        pass
