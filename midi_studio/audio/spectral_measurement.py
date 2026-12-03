"""Streaming spectral analysis of stereo PCM16.

Frequency-band energy is calculated independently
for each stereo channel.

The global FFT grid is independent of I/O block size.
Musical attribution uses the center of each window.
"""
import math
import wave

import numpy as np

from midi_studio.audio.acoustic_chronology import (
    validate_regions,
)
from midi_studio.audio.pcm_measurement import (
    check_format,
)


NFFT = 4096
HOP = 2048

BANDS = (
    "sub_bass",
    "bass",
    "lower_midrange",
    "midrange",
    "upper_midrange",
    "presence",
    "high",
)

EDGES = (
    60,250,500,2000,4000,6000
)


class SpectralPlan:

    def __init__(self,rate):

        if rate <= 0:
            raise ValueError("Invalid sample rate")

        self.rate = rate

        # Periodic Hann, appropriate for FFT windows.
        self.window = (
            .5-.5*np.cos(
                2*np.pi*np.arange(NFFT)/NFFT
            )
        )

        self.window_power = float(
            np.sum(self.window**2)
        )

        self.frequencies = np.fft.rfftfreq(
            NFFT,1/rate
        )

        self.band_indices = np.searchsorted(
            EDGES,self.frequencies,side="right"
        )

        # One-sided FFT energy accounting.
        # DC and Nyquist bins are not doubled.
        self.weights = np.full(
            NFFT//2+1,2.0
        )

        self.weights[0] = 1.0
        self.weights[-1] = 1.0

    def measure(self,samples):

        if samples.shape != (NFFT,2):
            raise ValueError("Invalid FFT window")

        x = samples.astype(np.float64)/32768

        weighted = x*self.window[:,None]

        transform = np.fft.rfft(
            weighted,axis=0
        )

        power = (
            np.abs(transform)**2
            * self.weights[:,None]
            / (NFFT*self.window_power)
        )

        energy = np.zeros(
            (len(BANDS),2),dtype=np.float64
        )

        for channel in range(2):

            energy[:,channel] = np.bincount(
                self.band_indices,
                weights=power[:,channel],
                minlength=len(BANDS),
            )

        # Parseval reference using time-domain samples.
        reference = (
            np.sum(weighted**2,axis=0)
            / self.window_power
        )

        observed = np.sum(energy,axis=0)

        error = float(
            np.max(np.abs(observed-reference))
        )

        if not np.allclose(
            observed,reference,
            rtol=1e-11,atol=1e-14,
        ):
            raise AssertionError(
                "FFT energy accounting failure"
            )

        return energy,error


def windows(path,block_frames):

    if block_frames <= 0:
        raise ValueError("Invalid I/O block")

    # Center the first window on frame zero.
    # Pad the boundaries with digital silence.
    pending = np.zeros(
        (NFFT//2,2),dtype=np.int16
    )

    center = 0
    read_count = 0

    with wave.open(str(path),"rb") as wf:

        if (
            wf.getnchannels()!=2
            or wf.getsampwidth()!=2
            or wf.getcomptype()!="NONE"
        ):
            raise ValueError("Stereo PCM16 required")

        total = wf.getnframes()

        while True:

            raw = wf.readframes(block_frames)

            if not raw:
                break

            if len(raw)%4:
                raise ValueError(
                    "Incomplete PCM frame"
                )

            samples = np.frombuffer(
                raw,dtype="<i2"
            ).reshape(-1,2)

            read_count += len(samples)

            pending = np.concatenate(
                (pending,samples),axis=0
            )

            offset = 0

            while (
                len(pending)-offset >= NFFT
                and center < total
            ):

                yield (
                    center,
                    pending[offset:offset+NFFT],
                )

                offset += HOP
                center += HOP

            pending = pending[offset:].copy()

        if read_count != total:
            raise ValueError("Truncated WAV")

    # Finish windows whose centers fall within
    # the actual realization.
    while center < total:

        if len(pending)<NFFT:

            pending = np.pad(
                pending,
                (
                    (0,NFFT-len(pending)),
                    (0,0),
                ),
            )

        yield center,pending[:NFFT]

        pending = pending[HOP:].copy()
        center += HOP


def describe(energy,count):

    totals = energy.sum(axis=1)
    grand = float(totals.sum())

    fractions = (
        totals/grand if grand else np.zeros(len(BANDS))
    )

    # These are normalized window-energy estimates,
    # not an exact partition of raw PCM sample energy.
    return {
        "window_count":count,
        "band_energy_sum":{
            name:float(value)
            for name,value in zip(BANDS,totals)
        },
        "band_fraction":{
            name:float(value)
            for name,value in zip(BANDS,fractions)
        } if grand else None,
        "channel_band_energy_sum":{
            name:[
                float(energy[i,0]),
                float(energy[i,1]),
            ]
            for i,name in enumerate(BANDS)
        },
        "mean_window_energy":
            grand/(2*count) if count else None,
    }


def analyze(path,regions,block_frames=4096):
    """Measure windowed spectral energy.

    Each FFT window is attributed to the region
    containing its center. Windows may include samples
    from adjacent chronological regions.

    Energy sums are normalized window-energy estimates,
    not an exact partition of raw PCM energy.
    """

    if type(block_frames) is not int or block_frames <= 0:
        raise ValueError("Invalid I/O block size")

    with wave.open(str(path),"rb") as wf:
        rate,frames = check_format(wf)

    regions = list(regions)
    validate_regions(regions,frames)

    plan = SpectralPlan(rate)

    overall = np.zeros(
        (len(BANDS),2),dtype=np.float64
    )

    region_energy = [
        np.zeros_like(overall)
        for _ in regions
    ]

    region_counts = [0]*len(regions)
    boundary_windows = 0
    edge_padded_windows = 0

    index = 0
    count = 0
    maximum_error = 0.0

    for center,samples in windows(
        path,block_frames
    ):

        energy,error = plan.measure(samples)

        maximum_error = max(
            maximum_error,error
        )

        while (
            index < len(regions)
            and center >= regions[index]["end_frame"]
        ):
            index += 1

        if index >= len(regions):
            raise AssertionError(
                "FFT center outside chronology"
            )

        region = regions[index]

        if not (
            region["start_frame"]
            <= center
            < region["end_frame"]
        ):
            raise RuntimeError(
                "FFT center outside assigned region"
            )

        start = center-NFFT//2
        end = start+NFFT

        if start < 0 or end > frames:
            edge_padded_windows += 1

        # Count windows whose actual, non-padding
        # support extends into a neighboring region.
        if (
            max(0,start)<region["start_frame"]
            or min(frames,end)>region["end_frame"]
        ):
            boundary_windows += 1

        overall += energy
        region_energy[index] += energy
        region_counts[index] += 1

        count += 1

    assert count == sum(region_counts)

    assert count == (
        math.ceil(frames/HOP) if frames else 0
    )

    reconstructed = np.zeros_like(overall)

    for energy in region_energy:
        reconstructed += energy

    np.testing.assert_allclose(
        reconstructed,overall,
        rtol=1e-11,atol=1e-12,
    )

    records = []

    for region,energy,n in zip(
        regions,region_energy,region_counts
    ):

        records.append({
            **region,
            **describe(energy,n),
        })

    return {
        "sample_rate":rate,
        "frames":frames,
        "fft_frames":NFFT,
        "hop_frames":HOP,
        "frequency_resolution_hz":rate/NFFT,
        "window_function":"periodic_hann",
        "boundary_policy":"zero_padding",
        "attribution":"window_center",
        "window_count":count,
        "boundary_crossing_windows":
            boundary_windows,
        "edge_padded_windows":
            edge_padded_windows,
        "maximum_parseval_error":
            maximum_error,
        "overall":describe(overall,count),
        "regions":records,
    }
