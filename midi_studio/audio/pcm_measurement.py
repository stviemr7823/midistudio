"""Deterministic streaming measurements of stereo PCM16.

Sample buffers are bounded by the selected I/O block size.
Returned analytical records grow with the number of intervals.

Integer accumulators preserve exact sample accounting across
different I/O and chronological partitions.
"""

import math
import wave

import numpy as np

from midi_studio.audio.acoustic_chronology import (
    validate_regions,
)

SCALE = 32768
NEAR_FULL_SCALE = 32736
DEFAULT_BLOCK_FRAMES = 4096

class Accumulator:

    def __init__(self):
        self.frames = 0
        self.sums = [0,0]
        self.squares = [0,0]
        self.peaks = [0,0]
        self.full_scale = [0,0]
        self.near_full_scale = [0,0]
        self.zero_samples = [0,0]

    def add(self,samples):
        if not len(samples):
            return

        x = samples.astype(np.int64)
        magnitude = np.abs(x)

        sums = np.sum(x,axis=0,dtype=np.int64)
        squares = np.sum(x*x,axis=0,dtype=np.int64)
        peaks = np.max(magnitude,axis=0)

        full = np.count_nonzero(
            (x == -32768) | (x == 32767),
            axis=0,
        )

        near = np.count_nonzero(
            magnitude >= NEAR_FULL_SCALE,
            axis=0,
        )

        zeros = np.count_nonzero(x == 0,axis=0)

        self.frames += len(samples)

        for c in range(2):
            self.sums[c] += int(sums[c])
            self.squares[c] += int(squares[c])
            self.peaks[c] = max(
                self.peaks[c],int(peaks[c])
            )
            self.full_scale[c] += int(full[c])
            self.near_full_scale[c] += int(near[c])
            self.zero_samples[c] += int(zeros[c])

    def merge(self,other):
        self.frames += other.frames

        for c in range(2):
            self.sums[c] += other.sums[c]
            self.squares[c] += other.squares[c]
            self.peaks[c] = max(
                self.peaks[c],other.peaks[c]
            )
            self.full_scale[c] += other.full_scale[c]
            self.near_full_scale[c] += (
                other.near_full_scale[c]
            )
            self.zero_samples[c] += (
                other.zero_samples[c]
            )

    def record(self):
        return {
            "frames":self.frames,
            "sums":self.sums.copy(),
            "squares":self.squares.copy(),
            "peaks":self.peaks.copy(),
            "full_scale":self.full_scale.copy(),
            "near_full_scale":
                self.near_full_scale.copy(),
            "zero_samples":self.zero_samples.copy(),
        }


def db(value):
    return 20*math.log10(value) if value > 0 else None


def describe(record):
    n = record["frames"]

    if not n:
        return {}

    peak = max(record["peaks"])/SCALE

    rms = math.sqrt(
        sum(record["squares"])/(2*n)
    )/SCALE

    channel_rms = [
        math.sqrt(s/n)/SCALE
        for s in record["squares"]
    ]

    return {
        "peak":peak,
        "peak_dbfs":db(peak),
        "headroom_db":
            -db(peak) if peak > 0 else None,
        "rms":rms,
        "rms_dbfs":db(rms),
        "channel_rms":channel_rms,
        "channel_rms_dbfs":[
            db(r) for r in channel_rms
        ],
        "dc_offset":[
            s/(n*SCALE)
            for s in record["sums"]
        ],
        "crest_factor_db":
            db(peak/rms) if rms > 0 else None,
        "full_scale_samples":
            sum(record["full_scale"]),
        "near_full_scale_samples":
            sum(record["near_full_scale"]),
        "zero_sample_fraction":
            sum(record["zero_samples"])/(2*n),
    }


def window_end(index,rate):
    # Exact quarter-second partition using integer frames.
    # Does not accumulate rounding error.
    return (index+1)*rate//4


def check_format(wf):
    if (
        wf.getnchannels() != 2
        or wf.getsampwidth() != 2
        or wf.getcomptype() != "NONE"
    ):
        raise ValueError("Stereo PCM16 WAV required")

    if wf.getframerate() < 4:
        raise ValueError("Unsupported sample rate")

    return wf.getframerate(),wf.getnframes()


def decode(raw):
    if len(raw)%4:
        raise ValueError("Incomplete PCM frame")

    return np.frombuffer(
        raw,dtype="<i2"
    ).reshape(-1,2)


def streaming(path,block_frames):
    if block_frames <= 0:
        raise ValueError("Invalid block size")

    overall = Accumulator()
    current = Accumulator()

    records = []
    position = 0
    start = 0
    index = 0

    with wave.open(str(path),"rb") as wf:

        rate,expected_frames = check_format(wf)
        end = window_end(index,rate)

        while True:
            raw = wf.readframes(block_frames)

            if not raw:
                break

            samples = decode(raw)
            offset = 0

            while offset < len(samples):

                take = min(
                    len(samples)-offset,
                    end-position,
                )

                current.add(
                    samples[offset:offset+take]
                )

                offset += take
                position += take

                if position == end:
                    overall.merge(current)

                    records.append({
                        "start_frame":start,
                        "end_frame":position,
                        **current.record(),
                    })

                    current = Accumulator()
                    start = position
                    index += 1
                    end = window_end(index,rate)

        if current.frames:
            overall.merge(current)

            records.append({
                "start_frame":start,
                "end_frame":position,
                **current.record(),
            })

    if (
        position != expected_frames
        or overall.frames != expected_frames
    ):
        raise ValueError("Incomplete PCM payload")

    return {
        "sample_rate":rate,
        "frames":position,
        "overall":overall.record(),
        "windows":records,
    }

def read_accumulator(wf,frames,block_frames=DEFAULT_BLOCK_FRAMES):
    """Measure an exact frame count from the current WAV position."""

    if block_frames <= 0 or frames < 0:
        raise ValueError("Invalid read extent")

    acc = Accumulator()
    remaining = frames

    while remaining:
        count = min(block_frames,remaining)
        raw = wf.readframes(count)

        if len(raw) != count*4:
            raise ValueError("Truncated stereo PCM payload")

        acc.add(decode(raw))
        remaining -= count

    if acc.frames != frames:
        raise ValueError("Incomplete frame measurement")

    return acc


def measure_extent(
    path,start_frame,end_frame,
    block_frames=DEFAULT_BLOCK_FRAMES,
):
    """Measure a selected half-open frame interval."""

    with wave.open(str(path),"rb") as wf:

        rate,total = check_format(wf)

        if (
            type(start_frame) is not int
            or type(end_frame) is not int
        ):
            raise ValueError("Integer frame boundaries required")

        if not 0 <= start_frame <= end_frame <= total:
            raise ValueError("Invalid audio extent")

        wf.setpos(start_frame)

        acc = read_accumulator(
            wf,end_frame-start_frame,block_frames
        )

    record = acc.record()

    return {
        "sample_rate":rate,
        "start_frame":start_frame,
        "end_frame":end_frame,
        "statistics":record,
        "measurements":describe(record),
    }


def measure_partition(
    path,regions,
    block_frames=DEFAULT_BLOCK_FRAMES,
):
    """Measure a contiguous, complete chronological partition.

    No audio samples are retained beyond the current read buffer.
    """

    overall = Accumulator()
    score = Accumulator()
    tail = Accumulator()
    records = []

    with wave.open(str(path),"rb") as wf:

        rate,total = check_format(wf)

        regions = list(regions)
        validate_regions(regions,total)

        cursor = 0

        for region in regions:

            start = region["start_frame"]
            end = region["end_frame"]

            if start != cursor or not start <= end <= total:
                raise ValueError("Invalid chronological partition")

            if region.get("frames",end-start) != end-start:
                raise ValueError("Inconsistent region length")

            kind = region["kind"]

            if kind not in ("measure","post_midi"):
                raise ValueError("Unknown chronological region")

            acc = read_accumulator(
                wf,end-start,block_frames
            )

            record = acc.record()

            overall.merge(acc)

            if kind == "measure":
                score.merge(acc)
            else:
                tail.merge(acc)

            records.append({
                **region,
                "statistics":record,
                "measurements":describe(record),
            })

            cursor = end

        if cursor != total:
            raise ValueError("Incomplete chronological partition")

    return {
        "sample_rate":rate,
        "frames":total,
        "overall_statistics":overall.record(),
        "score_statistics":score.record(),
        "post_midi_statistics":tail.record(),
        "overall":describe(overall.record()),
        "score":describe(score.record()),
        "post_midi":describe(tail.record()),
        "regions":records,
    }
