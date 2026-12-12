"""Read-only overview of notable MIDI instructions."""

from __future__ import annotations

from pathlib import Path
from hashlib import sha256

from PySide6.QtCore import Qt, QRectF, QPointF, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QScrollArea,
    QSizePolicy,
    QHBoxLayout,
    QToolButton,
    QScrollBar,
    QComboBox,
    QPlainTextEdit,
    QToolTip,
    QDoubleSpinBox,
    QSpinBox,
    QPushButton,
    QInputDialog,
    QMenu,
)

from midi_studio.midi.inspection.session import (
    MidiInspection,
)

from midi_studio.midi.inspection.event_map import (
    build_event_map,
)


from midi_studio.midi.gm_spec import GM_INSTRUMENTS


COLORS = {
    "tempo": "#d9a64e",
    "meter": "#a399d4",
    "key_signature": "#a399d4",
    "marker": "#a399d4",
    "sysex": "#be8e75",

    "program": "#bf8ed0",
    "bank": "#9269af",

    "volume": "#699bd0",
    "expression": "#69ba94",
    "pan": "#63b8ce",

    "sustain": "#a2ba75",
    "sostenuto": "#8da86b",
    "soft_pedal": "#829a68",
    "portamento": "#b9a46f",

    "modulation": "#d0aa79",
    "reverb": "#8291ca",
    "chorus": "#9b91ca",

    "pitch_bend": "#d5899e",
    "channel_pressure": "#bd9eb8",
    "key_pressure": "#bd9eb8",

    "reset": "#e19c60",
    "channel_mode": "#bf9a80",
    "other_controller": "#999999",
}


FAMILY_NAMES = {
    "tempo": "Tempo",
    "meter": "Time signature",
    "key_signature": "Key signature",
    "marker": "Marker",
    "program": "Program change",
    "bank": "Bank selection",
    "volume": "Volume",
    "expression": "Expression",
    "pan": "Pan",
    "sustain": "Sustain pedal",
    "sostenuto": "Sostenuto pedal",
    "soft_pedal": "Soft pedal",
    "pitch_bend": "Pitch bend",
    "channel_pressure": "Channel pressure",
    "key_pressure": "Polyphonic pressure",
    "reset": "Controller reset",
    "sysex": "System exclusive",
}


FILTERS = {
    "All events": None,
    "Tempo": ("tempo",),
    "Meter and structure": (
        "meter", "key_signature", "marker", "sysex",
    ),
    "Instrumentation": ("program", "bank"),
    "Dynamics": ("volume", "expression"),
    "Pan": ("pan",),
    "Pedals": (
        "sustain", "sostenuto",
        "soft_pedal", "portamento",
    ),
    "Effects": ("reverb", "chorus"),
    "Pitch and pressure": (
        "pitch_bend", "channel_pressure",
        "key_pressure", "modulation",
    ),
    "Other controllers": (
        "reset", "channel_mode", "other_controller",
    ),
    "Observations": (),
}


def family_name(family):

    return FAMILY_NAMES.get(
        family,
        family.replace("_", " ").capitalize(),
    )


class EventMapCanvas(QWidget):

    navigation_changed = Signal()
    candidates_changed = Signal(object)
    selection_changed = Signal(object)

    LABEL_WIDTH = 205

    MAX_ZOOM = 128
    HEADER_HEIGHT = 30
    ROW_HEIGHT = 34
    TEMPO_HEIGHT = 78
    RIGHT_MARGIN = 12

    def __init__(self, parent=None):
        super().__init__(parent)

        self.event_map = None
        self.message = "No MIDI document loaded."

        self.zoom = 1
        self.start_tick = 0
        self._lane_labels = {}

        self.filter_name = "All events"
        self.selected_identity = None

        self.setMouseTracking(True)

        self._cells = ()
        self._cell_width = None

        self.setMinimumHeight(120)

        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )

    def set_map(self, event_map, message=""):

        self.event_map = event_map
        self.message = message

        self.zoom = 1
        self.start_tick = 0

        self._lane_labels = self._build_lane_labels()

        self.clear_selection()

        self._cells = ()
        self._cell_width = None

        height = 120

        if event_map is not None:

            height = (
                self.HEADER_HEIGHT
                + self.TEMPO_HEIGHT
                + max(
                    0, len(event_map.lanes) - 1
                ) * self.ROW_HEIGHT
                + 8
            )

        self.setMinimumHeight(height)
        self.updateGeometry()
        self.update()
        self.navigation_changed.emit()

    def clear_selection(self):

        self.selected_identity = None

        self.candidates_changed.emit(())
        self.selection_changed.emit(None)

        self.update()

    def set_filter(self, name):

        if name not in FILTERS:
            raise ValueError("Unknown event filter")

        if name == self.filter_name:
            return

        self.filter_name = name
        self._cell_width = None

        self.clear_selection()
        self.update()

    def family_visible(self, family):

        families = FILTERS[self.filter_name]

        return (
            families is None
            or family in families
        )

    def observations_visible(self):

        return self.filter_name in (
            "All events", "Observations",
        )

    def select_identity(self, identity):

        if self.event_map is None:
            return

        item = self.event_map.event(identity)

        if not self.family_visible(item.family):
            return

        self.selected_identity = identity

        self.selection_changed.emit(item)

        self.update()

    def event_description(self, item):

        event = item.event

        name = family_name(item.family)

        if item.family == "tempo":

            tempo = event.value("tempo")

            return (
                f"{name} · "
                f"{60_000_000 / tempo:.3f} BPM"
            )

        if item.family == "program":

            program = event.value("program")

            return (
                f"{name} · Program {program}"
            )

        if item.family == "meter":

            return (
                f"{name} · "
                f"{event.value('numerator')}/"
                f"{event.value('denominator')}"
            )

        if event.message_type == "control_change":

            return (
                f"{name} · "
                f"CC {event.value('control')} · "
                f"{event.value('value')}"
            )

        return name

    def position_description(self, tick):

        position = self.event_map.position_at(tick)

        fraction = position.beat_fraction

        if fraction == 1:

            return (
                f"Measure {position.measure}, "
                f"end of beat {position.beat}"
            )

        label = (
            f"Measure {position.measure}, "
            f"beat {position.beat}"
        )

        if fraction:
            label += f" + {fraction}"

        return label

    def event_properties(self, item):

        event = item.event

        track, index = item.identity

        lines = [
            self.event_description(item),
            self.position_description(item.tick),
            f"Absolute tick: {item.tick}",
            f"Source: track {track}, event {index}",
            f"MIDI message: {event.message_type}",
        ]

        route = item.lane.route

        if route is not None:

            port = (
                "Unspecified"
                if route.port is None
                else str(route.port)
            )

            lines.extend([
                f"Channel: {route.channel + 1}",
                f"MIDI port: {port}",
                f"Lane: {self.lane_label(item.lane)}",
            ])

        if item.family == "tempo":

            tempo = event.value("tempo")

            lines.extend([
                f"Tempo: {60_000_000 / tempo:.6f} BPM",
                f"Raw tempo: {tempo} µs/quarter note",
            ])

            for segment in self.event_map.tempos:

                if segment.identity == item.identity:

                    lines.append(
                        "Effective until tick: "
                        f"{segment.end_tick}"
                    )

                    break

            else:

                lines.append(
                    "This declaration does not define "
                    "a prevailing tempo segment."
                )

        lines.append("")
        lines.append("Encoded properties:")

        for key, value in event.payload:

            display = repr(value)

            # Large text or SysEx payloads are
            # preserved in the source, but abbreviated
            # in this compact properties display.
            if len(display) > 500:

                display = display[:500] + "…"

            lines.append(f"{key}: {display}")

        return "\n".join(lines)

    def cell_rect(self, cell, geometry=None):

        if geometry is None:
            geometry = self.lane_geometry()

        y, height = geometry[cell.lane]

        columns = max(
            1, self._cell_width or 1
        )

        cell_width = (
            self.timeline_width() / columns
        )

        x = (
            self.LABEL_WIDTH
            + cell.column * cell_width
            + cell_width / 2
        )

        band = {
            "program": 0,
            "bank": 0,
            "volume": 1,
            "expression": 2,
        }.get(cell.family, 3)

        if cell.lane.route is not None:

            marker_y = y + 3 + band * 7
            marker_height = 6

        else:

            marker_y = y + 6
            marker_height = height - 12

        width = (
            max(3.0, cell_width)
            if cell.aggregated
            else 3.0
        )

        return QRectF(
            x - width / 2,
            marker_y,
            width,
            marker_height,
        )

    def tempo_ordinate(self, bpm):

        values = [
            segment.bpm
            for segment in self.event_map.tempos
        ]

        low = min(values)
        high = max(values)

        if high - low < 20:

            center = (low + high) / 2

            low = center - 10
            high = center + 10

        fraction = (
            (bpm - low) / (high - low)
        )

        return (
            self.HEADER_HEIGHT
            + self.TEMPO_HEIGHT
            - 16
            - fraction * (self.TEMPO_HEIGHT - 32)
        )

    def events_at(self, point):
        """Resolve every source event under a graphical hit."""

        if self.event_map is None:
            return ()

        if not (
            self.LABEL_WIDTH - 3
            <= point.x()
            <= self.width() - self.RIGHT_MARGIN + 3
        ):
            return ()

        if point.y() < self.HEADER_HEIGHT:
            return ()

        geometry = self.lane_geometry()

        candidates = {}

        start, end = self.visible_interval()

        if (
            self.family_visible("tempo")
            and point.y()
            < self.HEADER_HEIGHT + self.TEMPO_HEIGHT
        ):

            # Retain even superseded same-tick
            # tempo declarations as selectable evidence.
            for item in self.event_map.events_between(
                start, end,
                families=("tempo",),
            ):

                x = self.tick_x(item.tick)

                bpm = (
                    60_000_000
                    / item.event.value("tempo")
                )

                y = self.tempo_ordinate(bpm)

                if (
                    abs(point.x() - x) <= 6
                    and abs(point.y() - y) <= 7
                ):

                    candidates[item.identity] = item

            # Clicking a prevailing explicit segment
            # resolves to its originating declaration.
            if not candidates:

                for segment in self.event_map.tempos:

                    if segment.identity is None:
                        continue

                    if (
                        segment.end_tick < start
                        or segment.start_tick > end
                    ):
                        continue

                    x1 = self.tick_x(
                        max(start, segment.start_tick)
                    )

                    x2 = self.tick_x(
                        min(end, segment.end_tick)
                    )

                    y = self.tempo_ordinate(
                        segment.bpm
                    )

                    if (
                        x1 <= point.x() <= x2
                        and abs(point.y() - y) <= 5
                    ):

                        item = self.event_map.event(
                            segment.identity
                        )

                        candidates[item.identity] = item

        else:

            for cell in self.graphical_cells():

                if cell.lane.kind == "tempo":
                    continue

                rect = self.cell_rect(
                    cell, geometry
                )

                # Small tolerance, preserving all
                # overlapping graphical candidates.
                if rect.adjusted(
                    -3, -1, 3, 1
                ).contains(point):

                    for item in cell.events:

                        candidates[
                            item.identity
                        ] = item

        return tuple(
            sorted(
                candidates.values(),
                key=lambda item: (
                    item.tick,
                    item.identity,
                ),
            )
        )

    def mouseMoveEvent(self, event):

        items = self.events_at(
            event.position()
        )

        if not items:

            QToolTip.hideText()
            return

        if len(items) == 1:

            item = items[0]

            message = (
                self.event_description(item)
                + "\n"
                + self.position_description(item.tick)
            )

        else:

            message = (
                f"{len(items):,} MIDI instructions"
                "\nClick to inspect."
            )

        QToolTip.showText(
            event.globalPosition().toPoint(),
            message,
            self,
        )

    def mousePressEvent(self, event):

        if event.button() != Qt.MouseButton.LeftButton:

            super().mousePressEvent(event)
            return

        QToolTip.hideText()

        items = self.events_at(
            event.position()
        )

        if not items:

            self.clear_selection()

        else:

            self.candidates_changed.emit(items)

            if len(items) == 1:

                self.select_identity(
                    items[0].identity
                )

            else:

                # Require an explicit choice when
                # multiple source events are present.
                self.selected_identity = None

                self.selection_changed.emit(None)
                self.update()

        event.accept()

    def _paint_selection(self, painter):

        if self.selected_identity is None:
            return

        if self.event_map is None:
            return

        item = self.event_map.event(
            self.selected_identity
        )

        if not self.family_visible(item.family):
            return

        color = self.palette().highlight().color()

        painter.setPen(QPen(color, 2))

        painter.setBrush(
            Qt.BrushStyle.NoBrush
        )

        if item.family == "tempo":

            start, end = self.visible_interval()

            if start <= item.tick <= end:

                painter.drawEllipse(
                    QPointF(
                        self.tick_x(item.tick),
                        self.tempo_ordinate(
                            60_000_000
                            / item.event.value("tempo")
                        ),
                    ),
                    7, 7,
                )

            else:

                for segment in self.event_map.tempos:

                    if (
                        segment.identity == item.identity
                        and segment.end_tick >= start
                        and segment.start_tick <= end
                    ):

                        y = self.tempo_ordinate(
                            segment.bpm
                        )

                        painter.drawLine(
                            QPointF(
                                self.tick_x(max(
                                    start,
                                    segment.start_tick,
                                )),
                                y - 5,
                            ),
                            QPointF(
                                self.tick_x(min(
                                    end,
                                    segment.end_tick,
                                )),
                                y - 5,
                            ),
                        )

        else:

            for cell in self.graphical_cells():

                if any(
                    member.identity == item.identity
                    for member in cell.events
                ):

                    painter.drawRect(
                        self.cell_rect(cell).adjusted(
                            -3, -3, 3, 3
                        )
                    )

                    break

    def _build_lane_labels(self):

        if self.event_map is None:
            return {}

        programs = {}
        nonstandard_banks = set()

        for item in self.event_map.events:

            route = item.lane.route

            if route is None:
                continue

            if item.family == "program":

                programs.setdefault(
                    route, set()
                ).add(
                    item.event.value("program")
                )

            elif item.family == "bank":

                if item.event.value("value") != 0:

                    nonstandard_banks.add(route)

        ports = {
            lane.route.port
            for lane in self.event_map.lanes
            if lane.route is not None
        }

        labels = {}

        for lane in self.event_map.lanes:

            route = lane.route

            if route is None:

                labels[lane] = lane.label
                continue

            declared = programs.get(
                route, set()
            )

            if len(declared) > 1:

                name = "Multiple programs"

            elif route in nonstandard_banks:

                name = (
                    "Program "
                    + str(next(iter(declared)))
                    if declared
                    else "Bank selected"
                )

            elif route.channel == 9:

                name = "Percussion (GM)"

            elif not declared:

                name = "No program declared"

            else:

                program = next(iter(declared))

                name = GM_INSTRUMENTS.get(
                    program,
                    f"Program {program}",
                )

            label = f"{route.channel + 1} · {name}"

            if len(ports) > 1:

                port = (
                    "?"
                    if route.port is None
                    else str(route.port)
                )

                label += f" · P{port}"

            labels[lane] = label

        return labels

    def lane_label(self, lane):

        return self._lane_labels.get(
            lane, lane.label
        )

    def visible_span(self):

        if self.event_map is None:
            return 1

        extent = self.event_map.end_tick

        return max(
            1,
            (extent + self.zoom - 1)
            // self.zoom,
        )

    def visible_interval(self):

        if self.event_map is None:
            return 0, 0

        return (
            self.start_tick,
            min(
                self.event_map.end_tick,
                self.start_tick
                + self.visible_span(),
            ),
        )

    def maximum_start(self):

        if self.event_map is None:
            return 0

        return max(
            0,
            self.event_map.end_tick
            - self.visible_span(),
        )

    def set_start_tick(self, tick):

        tick = max(
            0,
            min(
                int(tick),
                self.maximum_start(),
            ),
        )

        if tick == self.start_tick:
            return

        self.start_tick = tick

        self._cell_width = None

        self.update()
        self.navigation_changed.emit()

    def set_zoom(self, zoom, anchor=0.5):

        zoom = max(
            1,
            min(
                self.MAX_ZOOM,
                int(zoom),
            ),
        )

        anchor = max(
            0.0, min(1.0, float(anchor))
        )

        if self.event_map is None:
            return

        if zoom == self.zoom:
            return

        old_span = self.visible_span()

        anchor_tick = (
            self.start_tick
            + old_span * anchor
        )

        self.zoom = zoom

        new_start = round(
            anchor_tick
            - self.visible_span() * anchor
        )

        self.start_tick = max(
            0,
            min(
                new_start,
                self.maximum_start(),
            ),
        )

        self._cell_width = None

        self.update()
        self.navigation_changed.emit()

    def fit_document(self):

        self.set_zoom(1)

        self.set_start_tick(0)

    def wheelEvent(self, event):

        if (
            event.modifiers()
            & Qt.KeyboardModifier.ControlModifier
        ):

            anchor = (
                event.position().x()
                - self.LABEL_WIDTH
            ) / self.timeline_width()

            delta = event.angleDelta().y()

            if delta > 0:

                self.set_zoom(
                    self.zoom * 2,
                    anchor,
                )

            elif delta < 0:

                self.set_zoom(
                    self.zoom // 2,
                    anchor,
                )

            event.accept()
            return

        event.ignore()

    def timeline_width(self):

        return max(
            1,
            self.width()
            - self.LABEL_WIDTH
            - self.RIGHT_MARGIN,
        )

    def tick_x(self, tick):

        if self.event_map is None:
            return float(self.LABEL_WIDTH)

        return (
            self.LABEL_WIDTH
            + (
                float(tick)
                - self.start_tick
            )
            / self.visible_span()
            * self.timeline_width()
        )

    def lane_geometry(self):

        if self.event_map is None:
            return {}

        geometry = {}
        y = self.HEADER_HEIGHT

        for lane in self.event_map.lanes:

            height = (
                self.TEMPO_HEIGHT
                if lane.kind == "tempo"
                else self.ROW_HEIGHT
            )

            geometry[lane] = (y, height)

            y += height

        return geometry

    def graphical_cells(self):

        if self.event_map is None:
            return ()

        columns = max(
            1, self.timeline_width() // 3
        )

        if columns != self._cell_width:

            start, end = self.visible_interval()

            self._cells = self.event_map.cells(
                start,
                end,
                columns,
                families=FILTERS[self.filter_name],
            )

            self._cell_width = columns

        return self._cells

    def _paint_measures(self, painter, bottom):

        palette = self.palette()

        grid = QColor(
            palette.text().color()
        )
        grid.setAlpha(35)

        text = palette.text().color()

        last_label = -1000.0

        start, end = self.visible_interval()

        for measure in self.event_map.measures:

            if not (
                start <= measure.start_tick <= end
            ):
                continue

            x = self.tick_x(
                measure.start_tick
            )

            # Suppress crowded divisions in the
            # whole-composition view.
            if x - last_label < 48:
                continue

            painter.setPen(QPen(grid, 1))

            painter.drawLine(
                QPointF(x, self.HEADER_HEIGHT),
                QPointF(x, bottom),
            )

            painter.setPen(text)

            painter.drawText(
                QRectF(x + 3, 0, 47, 27),
                Qt.AlignmentFlag.AlignVCenter,
                str(measure.number),
            )

            last_label = x

        end_x = self.tick_x(
            self.event_map.end_tick
        )

        painter.setPen(QPen(grid, 1))

        painter.drawLine(
            QPointF(end_x, self.HEADER_HEIGHT),
            QPointF(end_x, bottom),
        )

    def _paint_tempo(self, painter, y, height):

        segments = self.event_map.tempos

        if not segments:
            return

        values = [
            segment.bpm
            for segment in segments
        ]

        low = min(values)
        high = max(values)

        if high - low < 20:

            center = (high + low) / 2

            low = center - 10
            high = center + 10

        def ordinate(bpm):

            fraction = (
                (bpm - low)
                / (high - low)
            )

            return (
                y + height - 16
                - fraction * (height - 32)
            )

        previous_y = None

        start, end = self.visible_interval()

        for segment in segments:

            if (
                segment.end_tick < start
                or segment.start_tick > end
            ):
                continue

            x1 = self.tick_x(
                max(
                    start,
                    segment.start_tick,
                )
            )

            x2 = self.tick_x(
                min(
                    end,
                    segment.end_tick,
                )
            )

            level = ordinate(segment.bpm)

            color = QColor(COLORS["tempo"])

            if segment.implicit:

                color = QColor("#999999")

            pen = QPen(color, 1.8)

            if segment.implicit:

                pen.setStyle(
                    Qt.PenStyle.DashLine
                )

            painter.setPen(pen)

            if previous_y is not None:

                painter.drawLine(
                    QPointF(x1, previous_y),
                    QPointF(x1, level),
                )

            painter.drawLine(
                QPointF(x1, level),
                QPointF(x2, level),
            )

            if (
                not segment.implicit
                and start <= segment.start_tick <= end
            ):

                painter.setBrush(color)
                painter.drawEllipse(
                    QPointF(x1, level),
                    2.7, 2.7,
                )

            if x2 - x1 >= 42:

                painter.setPen(color)

                label = f"{segment.bpm:.1f}"
                label = label.removesuffix(".0")

                if segment.implicit:
                    label += " default"

                painter.drawText(
                    QPointF(
                        x1 + 4,
                        level - 5,
                    ),
                    label,
                )

            previous_y = level

    def _paint_cells(self, painter, geometry):

        for cell in self.graphical_cells():

            if cell.lane.kind == "tempo":
                continue

            rect = self.cell_rect(
                cell, geometry
            )

            color = QColor(
                COLORS.get(
                    cell.family, "#999999"
                )
            )

            if cell.aggregated:
                color.setAlpha(230)

            painter.fillRect(rect, color)

            if (
                cell.family == "meter"
                and not cell.aggregated
            ):

                event = cell.events[0].event

                label = (
                    f"{event.value('numerator')}/"
                    f"{event.value('denominator')}"
                )

                painter.setPen(color)

                painter.drawText(
                    QPointF(
                        rect.right() + 3,
                        rect.center().y() + 4,
                    ),
                    label,
                )

    def _paint_observations(
        self, painter, geometry
    ):

        for lane, (y, height) in geometry.items():

            if lane.kind != "observations":
                continue

            start, end = self.visible_interval()

            for item in self.event_map.observations_between(
                start, end
            ):

                x = self.tick_x(item.tick)

                color = QColor(
                    "#e3ac57"
                    if "conflict" in item.category
                    else "#a6a6a6"
                )

                painter.setPen(
                    QPen(color, 1.5)
                )

                painter.setBrush(color)

                painter.drawEllipse(
                    QPointF(
                        x, y + height / 2
                    ),
                    3.8, 3.8,
                )

    def paintEvent(self, event):

        painter = QPainter(self)

        try:

            painter.fillRect(
                self.rect(),
                self.palette().base(),
            )

            painter.setRenderHint(
                QPainter.RenderHint.Antialiasing
            )

            if self.event_map is None:

                painter.setPen(
                    self.palette().text().color()
                )

                painter.drawText(
                    self.rect(),
                    Qt.AlignmentFlag.AlignCenter,
                    self.message,
                )

                return

            geometry = self.lane_geometry()

            base = self.palette().base().color()

            alternate = (
                self.palette().alternateBase().color()
            )

            bottom = self.HEADER_HEIGHT

            for index, (lane, bounds) in enumerate(
                geometry.items()
            ):

                y, height = bounds

                painter.fillRect(
                    QRectF(
                        0, y,
                        self.width(), height,
                    ),
                    alternate if index % 2 == 0
                    else base,
                )

                bottom = y + height

            painter.save()

            painter.setClipRect(
                QRectF(
                    self.LABEL_WIDTH,
                    0,
                    self.timeline_width() + 2,
                    bottom,
                )
            )

            self._paint_measures(
                painter, bottom
            )

            painter.restore()

            # Restrict markers and contours to the
            # timeline, leaving lane labels unobscured.
            painter.save()

            painter.setClipRect(
                QRectF(
                    self.LABEL_WIDTH - 3,
                    self.HEADER_HEIGHT,
                    self.timeline_width() + 7,
                    bottom - self.HEADER_HEIGHT,
                )
            )

            for lane, (y, height) in geometry.items():

                if (
                    lane.kind == "tempo"
                    and self.family_visible("tempo")
                ):

                    self._paint_tempo(
                        painter, y, height
                    )

            self._paint_cells(
                painter, geometry
            )

            if self.observations_visible():

                self._paint_observations(
                    painter, geometry
                )

            self._paint_selection(painter)

            painter.restore()

            painter.setPen(
                self.palette().text().color()
            )

            painter.drawText(
                QRectF(
                    8, 0,
                    self.LABEL_WIDTH - 12,
                    self.HEADER_HEIGHT,
                ),
                Qt.AlignmentFlag.AlignVCenter,
                "Measure",
            )

            for lane, (y, height) in geometry.items():

                painter.setPen(
                    self.palette().text().color()
                )

                label = (
                    painter.fontMetrics().elidedText(
                        self.lane_label(lane),
                        Qt.TextElideMode.ElideRight,
                        self.LABEL_WIDTH - 16,
                    )
                )

                painter.drawText(
                    QRectF(
                        8, y,
                        self.LABEL_WIDTH - 16,
                        height,
                    ),
                    Qt.AlignmentFlag.AlignVCenter,
                    label,
                )

        finally:

            painter.end()


from midi_studio.midi.inspection.controller_edit import (
    EDITABLE_CONTROLLERS,
)


class EventMapView(QWidget):

    tempo_edit_requested = Signal(object)
    controller_edit_requested = Signal(object)
    program_edit_requested = Signal(object)
    initial_effects_requested = Signal(int)
    controller_insert_requested = Signal(object)
    controller_delete_requested = Signal(object)
    """Lazy document-bound Event Map presentation."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self._document = None
        self._loaded = False

        self._source_fingerprint = None
        self._tempo_edit_allowed = False
        self._initial_effects_allowed = False
        self._selected_item = None
        self._displayed_original_bpm = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)

        self.status = QLabel(
            "MIDI Event Map"
        )

        toolbar = QHBoxLayout()

        self.zoom_out = QToolButton(self)
        self.zoom_out.setText("−")
        self.zoom_out.setToolTip("Zoom out")

        self.zoom_in = QToolButton(self)
        self.zoom_in.setText("+")
        self.zoom_in.setToolTip("Zoom in")

        self.fit = QToolButton(self)
        self.fit.setText("Fit")
        self.fit.setToolTip("Fit entire composition")

        self.zoom_label = QLabel("1×")

        toolbar.addWidget(self.zoom_out)
        toolbar.addWidget(self.zoom_in)
        toolbar.addWidget(self.fit)
        toolbar.addWidget(self.zoom_label)

        self.event_filter = QComboBox(self)

        self.event_filter.addItems(
            list(FILTERS)
        )

        self.event_filter.setToolTip(
            "Visible MIDI event families"
        )

        toolbar.addWidget(self.event_filter)

        self.initial_effects_button = QPushButton("Initial Effects…", self)
        self.initial_effects_button.setToolTip("Insert or change initial MIDI Reverb and Chorus")
        self.initial_effects_button.setEnabled(False)
        self.initial_effects_button.clicked.connect(self._request_initial_effects)
        toolbar.addWidget(self.initial_effects_button)

        toolbar.addStretch(1)
        toolbar.addWidget(self.status)

        layout.addLayout(toolbar)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)

        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.canvas = EventMapCanvas()

        self.canvas.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.canvas.customContextMenuRequested.connect(self._controller_menu)
        self.scroll.setWidget(self.canvas)

        layout.addWidget(self.scroll, 1)

        navigation = QHBoxLayout()

        spacer = QWidget(self)

        spacer.setFixedWidth(
            self.canvas.LABEL_WIDTH
        )

        navigation.addWidget(spacer)

        self.timeline_scroll = QScrollBar(
            Qt.Orientation.Horizontal,
            self,
        )

        navigation.addWidget(
            self.timeline_scroll, 1
        )

        layout.addLayout(navigation)

        self.properties_panel = QWidget(self)

        properties_layout = QVBoxLayout(
            self.properties_panel
        )

        properties_layout.setContentsMargins(
            0, 0, 0, 0
        )

        self.event_candidates = QComboBox(
            self.properties_panel
        )

        self.event_candidates.setToolTip(
            "Choose an exact source MIDI instruction"
        )

        self.event_properties = QPlainTextEdit(
            self.properties_panel
        )

        self.event_properties.setReadOnly(True)
        self.event_properties.setMaximumHeight(150)

        self.event_heading = QLabel(
            self.properties_panel
        )

        self.event_heading.setTextFormat(
            Qt.TextFormat.PlainText
        )

        self.event_heading.setWordWrap(True)

        properties_layout.addWidget(
            self.event_heading
        )

        properties_layout.addWidget(
            self.event_candidates
        )

        self.event_candidates.hide()

        self.tempo_editor = QWidget(
            self.properties_panel
        )

        tempo_layout = QHBoxLayout(
            self.tempo_editor
        )

        tempo_layout.setContentsMargins(
            0, 0, 0, 0
        )

        self.tempo_bpm = QDoubleSpinBox(
            self.tempo_editor
        )

        self.tempo_bpm.setDecimals(2)
        self.tempo_bpm.setRange(20.0, 400.0)
        self.tempo_bpm.setSingleStep(1.0)
        self.tempo_bpm.setSuffix(" BPM")
        self.tempo_bpm.setKeyboardTracking(False)

        self.tempo_apply = QPushButton(
            "Apply", self.tempo_editor
        )

        self.tempo_apply.setEnabled(False)

        tempo_layout.addWidget(QLabel("Tempo:"))
        tempo_layout.addWidget(self.tempo_bpm)
        tempo_layout.addWidget(self.tempo_apply)
        tempo_layout.addStretch(1)

        properties_layout.addWidget(
            self.tempo_editor
        )

        self.tempo_editor.hide()

        self.tempo_apply.clicked.connect(
            self._request_tempo_edit
        )

        self.tempo_bpm.valueChanged.connect(
            self._update_tempo_editor
        )

        self.tempo_bpm.lineEdit().returnPressed.connect(
            self._request_tempo_edit
        )

        self.controller_editor = QWidget(
            self.properties_panel
        )

        controller_layout = QHBoxLayout(
            self.controller_editor
        )

        controller_layout.setContentsMargins(
            0, 0, 0, 0
        )

        self.controller_label = QLabel("Value:")

        self.controller_value = QSpinBox(
            self.controller_editor
        )

        self.controller_value.setRange(0, 127)
        self.controller_value.setKeyboardTracking(False)

        self.controller_apply = QPushButton(
            "Apply", self.controller_editor
        )

        self.controller_delete = QPushButton("Delete Event", self.controller_editor)
        self.controller_delete.setEnabled(False)
        self.controller_delete.clicked.connect(self._request_controller_delete)
        controller_layout.addWidget(self.controller_delete)

        self.controller_hint = QLabel(
            self.controller_editor
        )

        controller_layout.addWidget(
            self.controller_label
        )

        controller_layout.addWidget(
            self.controller_value
        )

        controller_layout.addWidget(
            self.controller_apply
        )

        controller_layout.addWidget(
            self.controller_hint
        )

        controller_layout.addStretch(1)

        properties_layout.addWidget(
            self.controller_editor
        )

        self.controller_editor.hide()

        self.controller_apply.setEnabled(False)

        self.controller_value.valueChanged.connect(
            self._update_controller_editor
        )

        self.controller_apply.clicked.connect(
            self._request_controller_edit
        )

        self.controller_value.lineEdit().returnPressed.connect(
            self._request_controller_edit
        )

        self.program_editor = QWidget(self.properties_panel)
        program_layout = QHBoxLayout(self.program_editor)
        program_layout.setContentsMargins(0, 0, 0, 0)
        self.program_value = QComboBox(self.program_editor)
        for number in range(128):
            name = GM_INSTRUMENTS.get(number, f"Program {number}")
            self.program_value.addItem(f"{number}: {name}", number)
        self.program_apply = QPushButton("Apply", self.program_editor)
        program_layout.addWidget(QLabel("Program (GM reference):"))
        program_layout.addWidget(self.program_value)
        program_layout.addWidget(self.program_apply)
        program_layout.addStretch(1)
        properties_layout.addWidget(self.program_editor)
        self.program_editor.hide()
        self.program_apply.setEnabled(False)
        self.program_value.currentIndexChanged.connect(self._update_program_editor)
        self.program_apply.clicked.connect(self._request_program_edit)

        self.details_toggle = QToolButton(
            self.properties_panel
        )

        self.details_toggle.setText("Technical details")

        self.details_toggle.setCheckable(True)

        self.details_toggle.setChecked(False)

        self.details_toggle.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )

        self.details_toggle.setArrowType(
            Qt.ArrowType.RightArrow
        )

        self.details_toggle.toggled.connect(
            self._toggle_details
        )

        properties_layout.addWidget(
            self.details_toggle
        )

        properties_layout.addWidget(
            self.event_properties
        )

        self.event_properties.hide()
        self.details_toggle.hide()

        layout.addWidget(self.properties_panel)

        self.properties_panel.hide()

        self._candidates = ()

        self.canvas.candidates_changed.connect(
            self._show_candidates
        )

        self.canvas.selection_changed.connect(
            self._show_properties
        )

        self.event_candidates.currentIndexChanged.connect(
            self._candidate_selected
        )

        self.event_filter.currentTextChanged.connect(
            self.canvas.set_filter
        )

        self.zoom_out.clicked.connect(
            lambda: self.canvas.set_zoom(
                self.canvas.zoom // 2
            )
        )

        self.zoom_in.clicked.connect(
            lambda: self.canvas.set_zoom(
                self.canvas.zoom * 2
            )
        )

        self.fit.clicked.connect(
            self.canvas.fit_document
        )

        self.timeline_scroll.valueChanged.connect(
            self._scroll_changed
        )

        self.canvas.navigation_changed.connect(
            self._update_navigation
        )

        self._update_navigation()

        legend = QLabel(
            "Tempo · Program / bank · Volume · "
            "Expression · Other controllers · "
            "Observations"
        )

        legend.setWordWrap(True)

        layout.addWidget(legend)

        self.legend = legend

        # Use colored text for the principal event groups.
        self.legend.setText(
            '<span style="color:#d9a64e">Tempo</span>'
            ' · '
            '<span style="color:#bf8ed0">Program / bank</span>'
            ' · '
            '<span style="color:#699bd0">Volume</span>'
            ' · '
            '<span style="color:#69ba94">Expression</span>'
            ' · Other controllers · Observations'
        )

    def _toggle_details(self, expanded):

        self.details_toggle.setArrowType(
            Qt.ArrowType.DownArrow
            if expanded
            else Qt.ArrowType.RightArrow
        )

        self.event_properties.setVisible(
            expanded
            and self._selected_item is not None
        )

    def _show_candidates(self, items):

        self._candidates = tuple(items)

        combo = self.event_candidates

        combo.blockSignals(True)

        try:

            combo.clear()

            if len(items) > 1:

                combo.addItem(
                    f"Choose from {len(items):,} instructions…"
                )

            for item in items:

                combo.addItem(
                    self.canvas.event_description(item)
                    + " — "
                    + self.canvas.position_description(
                        item.tick
                    ),
                    item.identity,
                )

            combo.setVisible(len(items) > 1)

            if not items:

                self.properties_panel.hide()

            else:

                self.properties_panel.show()

        finally:

            combo.blockSignals(False)

    def _candidate_selected(self, index):

        identity = (
            self.event_candidates.itemData(index)
        )

        if identity is None:

            self.canvas.selected_identity = None
            self.canvas.update()

            self._show_properties(None)

            return

        self.canvas.select_identity(
            tuple(identity)
        )

    def _show_properties(self, item):

        self._selected_item = item

        self._displayed_original_bpm = None

        self.details_toggle.setChecked(False)
        self.details_toggle.hide()
        self.event_properties.hide()

        self.tempo_editor.hide()
        self.tempo_apply.setEnabled(False)

        self.controller_editor.hide()
        self.controller_apply.setEnabled(False)
        self.program_editor.hide()
        self.program_apply.setEnabled(False)

        if item is None:

            if self._candidates:

                self.event_heading.setText(
                    "Choose an individual MIDI instruction."
                )

                self.event_heading.show()

                self.event_properties.setPlainText(
                    "Choose an individual MIDI instruction."
                )

            else:

                self.event_properties.clear()
                self.event_heading.clear()
                self.event_heading.hide()

            return

        combo = self.event_candidates

        combo.blockSignals(True)

        try:

            for index in range(combo.count()):

                identity = combo.itemData(index)

                if (
                    identity is not None
                    and tuple(identity) == item.identity
                ):

                    combo.setCurrentIndex(index)
                    break

        finally:

            combo.blockSignals(False)

        self.event_properties.setPlainText(
            self.canvas.event_properties(item)
        )

        self.event_heading.setText(
            self.canvas.event_description(item)
            + " — "
            + self.canvas.position_description(
                item.tick
            )
        )

        self.event_heading.show()

        self.details_toggle.show()

        self.properties_panel.show()

        if item.family == "tempo":

            tempo = item.event.value("tempo")

            bpm = 60_000_000 / tempo

            # Do not silently clamp an encoded
            # tempo outside the supported editor range.
            if 20.0 <= bpm <= 400.0:

                self.tempo_bpm.blockSignals(True)

                try:
                    self.tempo_bpm.setValue(bpm)

                    # The displayed decimal value is
                    # not the authoritative MIDI tempo.
                    self._displayed_original_bpm = (
                        self.tempo_bpm.value()
                    )

                finally:
                    self.tempo_bpm.blockSignals(False)

                self.tempo_editor.show()

        self._update_tempo_editor()

        if (
            item.event.message_type == "control_change"
            and item.event.value("control")
                in EDITABLE_CONTROLLERS
        ):

            controller = item.event.value("control")

            name = EDITABLE_CONTROLLERS[controller]

            self.controller_label.setText(
                name + ":"
            )

            self.controller_value.blockSignals(True)

            try:

                self.controller_value.setValue(
                    item.event.value("value")
                )

            finally:

                self.controller_value.blockSignals(False)

            self.controller_editor.show()

        self._update_controller_editor()
        if item.event.message_type == "program_change":
            self.program_value.blockSignals(True)
            try:
                self.program_value.setCurrentIndex(
                    self.program_value.findData(item.event.value("program"))
                )
            finally:
                self.program_value.blockSignals(False)
            self.program_editor.show()
        self._update_program_editor()

    def set_initial_effects_allowed(self, allowed):
        self._initial_effects_allowed = bool(allowed)
        self._update_initial_effects_button()

    def _initial_effects_eligible(self):
        return bool(self._initial_effects_allowed
                    and self._document is not None
                    and self._source_fingerprint is not None
                    and self.canvas.event_map is not None
                    and getattr(self._document, "channels", None))

    def _update_initial_effects_button(self):
        self.initial_effects_button.setEnabled(self._initial_effects_eligible())

    def _request_initial_effects(self):
        if not self._initial_effects_eligible():
            return
        document = self._document
        fingerprint = self._source_fingerprint
        channels = sorted(document.channels)
        labels = [f"{ch + 1:02d} — {document.channels[ch].display_name}"
                  for ch in channels]
        selected, accepted = QInputDialog.getItem(
            self, "Initial MIDI effects", "Channel:", labels, 0, False)
        if (not accepted or selected not in labels
                or not self._initial_effects_eligible()
                or self._document is not document
                or self._source_fingerprint != fingerprint):
            return
        self.initial_effects_requested.emit(channels[labels.index(selected)])

    def set_tempo_edit_allowed(self, allowed):

        self._tempo_edit_allowed = bool(allowed)

        self._update_tempo_editor()
        self._update_controller_editor()
        self._update_program_editor()

    def _tempo_selection_eligible(self):

        item = self._selected_item

        if (
            not self._tempo_edit_allowed
            or item is None
            or item.family != "tempo"
            or self._source_fingerprint is None
            or self._document is None
            or self.canvas.event_map is None
            or self.canvas.selected_identity != item.identity
        ):

            return False

        bpm = (
            60_000_000
            / item.event.value("tempo")
        )

        if not 20.0 <= bpm <= 400.0:
            return False

        # Preserve the existing tempo planner's
        # conservative ambiguity restriction.
        same_tick = (
            self.canvas.event_map.events_between(
                item.tick,
                item.tick,
                families=("tempo",),
            )
        )

        return len(same_tick) == 1

    def _update_tempo_editor(self, *_):

        eligible = self._tempo_selection_eligible()

        self.tempo_bpm.setEnabled(eligible)

        changed = False

        if eligible:

            original = (
                self._selected_item.event.value("tempo")
            )

            proposed = round(
                60_000_000 / self.tempo_bpm.value()
            )

            changed = (
                self._displayed_original_bpm is not None

                and self.tempo_bpm.value()
                    != self._displayed_original_bpm

                and original != proposed
            )

        self.tempo_apply.setEnabled(
            eligible and changed
        )

    def _request_tempo_edit(self):

        self._update_tempo_editor()

        if not self.tempo_apply.isEnabled():
            return

        item = self._selected_item

        self.tempo_edit_requested.emit((
            self._document,
            self._source_fingerprint,
            item,
            self.tempo_bpm.value(),
        ))

    def _controller_selection_eligible(self):

        item = self._selected_item

        return bool(
            self._tempo_edit_allowed
            and self._document is not None
            and self._source_fingerprint is not None
            and self.canvas.event_map is not None
            and item is not None
            and self.canvas.selected_identity
                == item.identity
            and item.event.message_type
                == "control_change"
            and item.event.value("control")
                in EDITABLE_CONTROLLERS
        )

    def _update_controller_editor(self, *_):

        item = self._selected_item

        eligible = self._controller_selection_eligible()

        self.controller_delete.setEnabled(eligible)
        self.controller_value.setEnabled(eligible)

        self.controller_apply.setEnabled(
            eligible
            and self.controller_value.value()
                != item.event.value("value")
        )

        hint = ""

        if (
            item is not None
            and item.event.message_type
                == "control_change"
        ):

            controller = item.event.value("control")
            value = self.controller_value.value()

            if controller == 10:

                hint = (
                    "Centered" if value == 64
                    else "Left" if value < 64
                    else "Right"
                )

            elif controller == 64:

                hint = (
                    "Pedal on" if value >= 64
                    else "Pedal off"
                )

        self.controller_hint.setText(hint)

    def _request_controller_delete(self):
        if self._controller_selection_eligible():
            self.controller_delete_requested.emit((self._document,
                self._source_fingerprint, self._selected_item))

    def _controller_menu(self, point):
        canvas = self.canvas
        if not self._tempo_edit_allowed or canvas.event_map is None:
            return
        document, fingerprint = self._document, self._source_fingerprint
        if document is None or fingerprint is None:
            return
        if not canvas.LABEL_WIDTH <= point.x() <= canvas.LABEL_WIDTH + canvas.timeline_width():
            return
        lane = next((lane for lane, (y, height) in canvas.lane_geometry().items()
                     if y <= point.y() < y + height), None)
        if lane is None or lane.route is None:
            return
        tick = min(canvas.event_map.end_tick, max(0, round(canvas.start_tick +
            (point.x() - canvas.LABEL_WIDTH) * canvas.visible_span() / canvas.timeline_width())))
        items = canvas.events_at(QPointF(point))
        menu = QMenu(self)
        insert = menu.addAction("Insert Controller…")
        inspect = menu.addAction("Select Event(s)") if items else None
        choice = menu.exec(canvas.mapToGlobal(point))
        if (not self._tempo_edit_allowed or self._document is not document
                or self._source_fingerprint != fingerprint):
            return
        if choice is insert:
            self.controller_insert_requested.emit((document, fingerprint, lane.route, tick))
        elif inspect is not None and choice is inspect:
            canvas.clear_selection()
            canvas.candidates_changed.emit(items)
            if len(items) == 1:
                canvas.select_identity(items[0].identity)

    def _request_controller_edit(self):

        self._update_controller_editor()

        if not self.controller_apply.isEnabled():
            return

        self.controller_edit_requested.emit((
            self._document,
            self._source_fingerprint,
            self._selected_item,
            self.controller_value.value(),
        ))

    def _program_selection_eligible(self):
        item = self._selected_item
        return bool(
            self._tempo_edit_allowed
            and self._document is not None
            and self._source_fingerprint is not None
            and self.canvas.event_map is not None
            and item is not None
            and self.canvas.selected_identity == item.identity
            and item.event.message_type == "program_change"
        )

    def _update_program_editor(self, *_):
        eligible = self._program_selection_eligible()
        self.program_value.setEnabled(eligible)
        self.program_apply.setEnabled(bool(
            eligible and self.program_value.currentData() is not None
            and self.program_value.currentData() != self._selected_item.event.value("program")
        ))

    def _request_program_edit(self):
        self._update_program_editor()
        if self.program_apply.isEnabled():
            self.program_edit_requested.emit((
                self._document, self._source_fingerprint,
                self._selected_item, self.program_value.currentData(),
            ))

    def _scroll_changed(self, value):

        maximum = self.canvas.maximum_start()

        limit = self.timeline_scroll.maximum()

        if maximum and limit:

            tick = round(
                maximum * value / limit
            )

            self.canvas.set_start_tick(tick)

    def _update_navigation(self):

        self._update_initial_effects_button()
        canvas = self.canvas

        available = (
            canvas.event_map is not None
        )

        self.zoom_out.setEnabled(
            available and canvas.zoom > 1
        )

        self.zoom_in.setEnabled(
            available
            and canvas.zoom < canvas.MAX_ZOOM
        )

        self.fit.setEnabled(
            available and canvas.zoom > 1
        )

        self.zoom_label.setText(
            f"{canvas.zoom}×"
        )

        maximum = canvas.maximum_start()

        # Keep the scrollbar within Qt's integer
        # limits even for very long MIDI documents.

        limit = min(
            maximum, 1_000_000
        )

        self.timeline_scroll.blockSignals(True)

        try:

            self.timeline_scroll.setRange(
                0, limit
            )

            self.timeline_scroll.setEnabled(
                available and maximum > 0
            )

            if maximum:

                page = max(
                    1,
                    round(
                        canvas.visible_span()
                        * limit / maximum
                    ),
                )

                self.timeline_scroll.setPageStep(
                    min(page, 1_000_000)
                )

                self.timeline_scroll.setSingleStep(
                    max(1, page // 16)
                )

                self.timeline_scroll.setValue(
                    round(
                        canvas.start_tick
                        * limit / maximum
                    )
                )

        finally:

            self.timeline_scroll.blockSignals(False)

        if available:

            start, end = canvas.visible_interval()

            event_map = canvas.event_map

            first = event_map.position_at(
                start
            ).measure

            last = event_map.position_at(
                end
            ).measure

            self.status.setText(
                f"Measures {first:,}–{last:,}"
                f" / {len(event_map.measures):,}"
                f" · {len(event_map.events):,} events"
            )

    def invalidate_document(self, document):

        self._document = document
        self._loaded = False

        self._source_fingerprint = None

        self.canvas.set_map(
            None,
            (
                "No MIDI document loaded."
                if document is None
                else "Event Map ready to generate."
            ),
        )

        self.status.setText(
            "MIDI Event Map"
        )

        if self.isVisible():
            self.ensure_loaded()

    def ensure_loaded(self):

        if self._loaded:
            return

        if self._document is None:
            return

        try:

            path = Path(
                self._document.filepath
            )

            fingerprint = sha256(
                path.read_bytes()
            ).hexdigest()

            inspection = MidiInspection.from_file(
                path
            )

            event_map = build_event_map(
                inspection
            )

            if sha256(
                path.read_bytes()
            ).hexdigest() != fingerprint:

                raise RuntimeError(
                    "MIDI document changed during inspection"
                )

            self._source_fingerprint = fingerprint

        except Exception as exc:

            self.canvas.set_map(
                None,
                f"Event Map unavailable: {exc}",
            )

            self.status.setText(
                "Event Map unavailable"
            )

            self._loaded = True

            return

        self.canvas.set_map(event_map)

        self.status.setText(
            f"{len(event_map.measures):,} measures"
            f" · {len(inspection.routes())} routes"
            f" · {len(event_map.events):,} events"
        )

        self._loaded = True

        self._update_navigation()

    def showEvent(self, event):

        super().showEvent(event)

        self.ensure_loaded()
