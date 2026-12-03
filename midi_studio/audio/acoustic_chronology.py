"""Exact nominal MIDI-to-audio frame correspondence."""

import bisect
import math

from fractions import Fraction


class ExactClock:
    """Exact integration of existing MIDI tempo evidence."""

    def __init__(self,timeline,tpb):
        if tpb <= 0:
            raise ValueError("Positive PPQN required")

        self.tpb = tpb
        self.ticks = []
        self.times = []
        self.tempos = []

        previous_tick = 0
        previous_tempo = 500000
        elapsed = Fraction(0)

        for point in timeline:
            tick = point.tick

            if tick < previous_tick or point.tempo_us <= 0:
                raise ValueError("Invalid tempo chronology")

            elapsed += Fraction(
                (tick-previous_tick)*previous_tempo,
                tpb*1000000,
            )

            self.ticks.append(tick)
            self.times.append(elapsed)
            self.tempos.append(point.tempo_us)

            previous_tick = tick
            previous_tempo = point.tempo_us

    def seconds(self,tick):
        tick = Fraction(tick)

        if tick < 0:
            raise ValueError("Negative musical position")

        i = bisect.bisect_right(self.ticks,tick)-1

        if i < 0:
            return tick*Fraction(500000,self.tpb*1000000)

        return self.times[i] + (
            (tick-self.ticks[i])
            * Fraction(self.tempos[i],self.tpb*1000000)
        )

    def frame(self,tick,rate):
        if rate <= 0:
            raise ValueError("Invalid sample rate")

        position = self.seconds(tick)*rate

        # First sample timestamp at or after boundary.
        # All intervals are half-open [start,end).
        return math.ceil(position)


def regions(clock,measure_map,rate,audio_frames):

    terminal = clock.frame(
        measure_map.total_ticks,rate
    )

    if terminal > audio_frames:
        raise ValueError(
            "Audio shorter than nominal MIDI chronology"
        )

    rows = []

    for m in measure_map.measures:

        start = clock.frame(m.start_tick,rate)
        end = clock.frame(m.end_tick,rate)

        rows.append({
            "kind":"measure",
            "measure":m.index+1,
            "start_tick":str(m.start_tick),
            "end_tick":str(m.end_tick),
            "meter":f"{m.numerator}/{m.denominator}",
            "partial":m.partial,
            "start_frame":start,
            "end_frame":end,
            "frames":end-start,
        })

    if terminal < audio_frames:
        rows.append({
            "kind":"post_midi",
            "measure":None,
            "start_tick":None,
            "end_tick":None,
            "start_frame":terminal,
            "end_frame":audio_frames,
            "frames":audio_frames-terminal,
        })

    validate_regions(rows,audio_frames)

    return rows


def validate_regions(rows,total_frames):
    """Validate a complete half-open audio partition.

    Zero-length regions are permitted. Frame positions
    must be integers and the partition must cover the
    complete realization without gaps or overlaps.
    """

    if type(total_frames) is not int or total_frames < 0:
        raise ValueError("Invalid total frame count")

    cursor = 0

    for row in rows:

        start = row.get("start_frame")
        end = row.get("end_frame")

        if type(start) is not int or type(end) is not int:
            raise ValueError("Integer frame boundaries required")

        if start != cursor or not start <= end <= total_frames:
            raise ValueError("Invalid chronological partition")

        if "frames" in row:
            length = row["frames"]

            if type(length) is not int or length != end-start:
                raise ValueError("Inconsistent region length")

        cursor = end

    if cursor != total_frames:
        raise ValueError("Incomplete chronological partition")
