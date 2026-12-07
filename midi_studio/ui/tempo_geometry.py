"""Read-only musical-time geometry for the tempo lane."""

from bisect import bisect_right
from dataclasses import dataclass
from math import ceil, floor, isfinite


@dataclass(frozen=True, slots=True)
class TempoSample:
    tick: float
    bpm: float


class TempoCurve:
    """Indexed stepped tempo curve.

    The source is the parsed document tempo map.
    Construct once per document revision rather
    than scanning all tempo events on every repaint.
    """

    def __init__(self, tempo_map, scale="standard"):
        effective = {0: 120.0}

        for point in tempo_map:
            tick = int(point.tick)
            bpm = float(point.bpm)

            if (
                tick >= 0
                and isfinite(bpm)
                and bpm > 0
            ):
                effective[tick] = bpm

        self.samples = tuple(
            TempoSample(tick, bpm)
            for tick, bpm in sorted(
                effective.items()
            )
        )

        self._ticks = tuple(
            sample.tick
            for sample in self.samples
        )

        values = [
            sample.bpm
            for sample in self.samples
        ]

        self.set_scale(scale)

    def set_scale(self, scale, additional=()):
        values = [
            sample.bpm
            for sample in self.samples
        ]

        values.extend(
            float(value)
            for value in additional
            if isfinite(value) and value > 0
        )

        if scale == "standard":
            self.minimum = min(20.0, min(values))
            self.maximum = max(240.0, max(values))

        elif scale == "extended":
            self.minimum = min(20.0, min(values))
            self.maximum = max(400.0, max(values))

        elif scale == "fit":
            low = min(values)
            high = max(values)

            margin = max(
                10.0, (high - low) * 0.15
            )

            self.minimum = max(
                1.0,
                floor((low - margin) / 10) * 10.0,
            )

            self.maximum = max(
                self.minimum + 20.0,
                ceil((high + margin) / 10) * 10.0,
            )

        else:
            raise ValueError("Unknown tempo scale")

        self.scale = scale

    def grid_labels(self):
        span = self.maximum - self.minimum

        target = span / 5

        step = next(
            (
                value
                for value in (
                    5, 10, 20, 40, 50, 80,
                    100, 200, 400, 800,
                    1000, 2000, 5000,
                )
                if value >= target
            ),
            ceil(target),
        )

        labels = [self.minimum]

        first = ceil(
            self.minimum / step
        ) * step

        value = first

        while value < self.maximum:
            if (
                value - self.minimum >= span * 0.10
                and self.maximum - value >= span * 0.10
            ):
                labels.append(float(value))

            value += step

        labels.append(self.maximum)

        return tuple(labels)

    def bpm_at(self, tick):
        index = max(
            0,
            bisect_right(
                self._ticks, tick
            ) - 1,
        )

        return self.samples[index].bpm

    def visible_events(self, start, end):
        if end <= start:
            return ()

        first = bisect_right(
            self._ticks, start
        )

        last = bisect_right(
            self._ticks, end
        )

        return self.samples[first:last]

    def stepped_points(self, start, end):
        """Return true stepped geometry, including
        the prevailing tempo at the left boundary.
        """

        if end <= start:
            return ()

        bpm = self.bpm_at(start)

        points = [
            TempoSample(start, bpm)
        ]

        for event in self.visible_events(
            start, end
        ):
            if event.bpm == bpm:
                continue

            points.append(
                TempoSample(event.tick, bpm)
            )

            bpm = event.bpm

            points.append(
                TempoSample(event.tick, bpm)
            )

        if points[-1].tick != end:
            points.append(
                TempoSample(end, bpm)
            )

        return tuple(points)

    def bpm_to_y(self, bpm, top, height):
        fraction = (
            (bpm - self.minimum)
            / (self.maximum - self.minimum)
        )

        return (
            top + height
            * (1.0 - fraction)
        )

    def y_to_bpm(self, y, top, height):
        if height <= 0:
            return self.minimum

        fraction = 1.0 - (
            (y - top) / height
        )

        fraction = max(
            0.0, min(1.0, fraction)
        )

        return (
            self.minimum
            + fraction
            * (self.maximum - self.minimum)
        )
