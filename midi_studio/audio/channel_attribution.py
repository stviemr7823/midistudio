"""On-demand acoustic attribution of MIDI channels.

Channel measurements describe isolated realizations,
not additive percentages of the mixed signal's energy.

Original MIDI and canonical mixed cache remain unchanged.
"""

import math
import shutil
import tempfile
import wave

from pathlib import Path

import mido
import numpy as np

from midi_studio.midi.channel_isolation import (
    inventory,isolate,verify,
)

from midi_studio.audio.analytical_renderer import (
    AnalyticalRenderer,
    renderer_version,
)

from midi_studio.audio.pcm_measurement import (
    measure_extent,
    check_format,
)

from midi_studio.audio.spectral_measurement import (
    SpectralPlan,BANDS,NFFT,HOP,
)

MAX_RECONSTRUCTION_SECONDS = 10

def read_passage(path,start,end,rate):

    with wave.open(str(path),"rb") as wf:

        actual_rate,frames = check_format(wf)

        if actual_rate != rate:
            raise ValueError("Audio sample rate mismatch")

        if (
            type(start) is not int
            or type(end) is not int
            or not 0 <= start < end
        ):
            raise ValueError("Invalid passage extent")

        if end>frames:
            raise ValueError(
                "Realization shorter than target passage"
            )

        wf.setpos(start)
        raw = wf.readframes(end-start)

    if len(raw)!=(end-start)*4:
        raise ValueError("Incomplete PCM passage")

    return np.frombuffer(
        raw,dtype="<i2"
    ).reshape(-1,2).astype(np.float64)/32768


def db(value):
    return 20*math.log10(value) if value>0 else None


def levels(samples):

    energy = float(np.sum(samples**2))

    rms = math.sqrt(
        energy/samples.size
    )

    peak = float(
        np.max(np.abs(samples))
    )

    return {
        "energy":energy,
        "rms":rms,
        "rms_dbfs":db(rms),
        "peak":peak,
        "peak_dbfs":db(peak),
    }


def comparison(reference,candidate):

    residual = reference-candidate

    a = levels(reference)
    b = levels(candidate)
    error = levels(residual)

    reference_energy = a["energy"]

    relative_error = (
        math.sqrt(error["energy"]/reference_energy)
        if reference_energy else None
    )

    return {
        "reference":a,
        "candidate":b,
        "residual":error,
        "relative_rms_error":relative_error,
        "residual_relative_db":
            db(relative_error)
            if relative_error is not None else None,
        "exact_sample_match":
            bool(np.array_equal(reference,candidate)),
    }


def spectral_passage(path,start,end,rate):

    # Use the same global FFT centers as MS36.4.
    first = ((start+HOP-1)//HOP)*HOP

    total = np.zeros(
        (len(BANDS),2),dtype=np.float64
    )

    plan = SpectralPlan(rate)
    count = 0

    with wave.open(str(path),"rb") as wf:

        actual_rate,frames = check_format(wf)

        if actual_rate != rate:
            raise ValueError("Audio sample rate mismatch")

        if (
            type(start) is not int
            or type(end) is not int
            or not 0 <= start < end <= frames
        ):
            raise ValueError("Invalid spectral passage")

        for center in range(first,end,HOP):

            a = center-NFFT//2
            b = a+NFFT

            left = max(0,a)
            right = min(frames,b)

            samples = np.zeros(
                (NFFT,2),dtype=np.int16
            )

            if left<right:
                wf.setpos(left)

                raw = wf.readframes(right-left)

                if len(raw)!=(right-left)*4:
                    raise ValueError("Incomplete spectral window")

                values = np.frombuffer(
                    raw,dtype="<i2"
                ).reshape(-1,2)

                samples[
                    left-a:right-a
                ] = values

            energy,_ = plan.measure(samples)

            total += energy
            count += 1

    grand = float(total.sum())

    return {
        "window_count":count,
        "band_energy_sum":{
            band:float(total[i].sum())
            for i,band in enumerate(BANDS)
        },
        "band_fraction":{
            band:float(total[i].sum()/grand)
            for i,band in enumerate(BANDS)
        } if grand else None,
    }


def measure_source(path,start,end,rate):
    """Use permanent amplitude equipment and local FFT windows."""

    amplitude = measure_extent(path,start,end)

    if amplitude["sample_rate"] != rate:
        raise ValueError("Audio sample rate mismatch")

    statistics = amplitude["statistics"]
    measurements = amplitude["measurements"]

    return {
        "levels":{
            "energy":sum(statistics["squares"])/32768**2,
            "rms":measurements["rms"],
            "rms_dbfs":measurements["rms_dbfs"],
            "peak":measurements["peak"],
            "peak_dbfs":measurements["peak_dbfs"],
        },
        "statistics":statistics,
        "spectrum":spectral_passage(
            path,start,end,rate
        ),
    }


def select_channels(original,channels=None):

    available = inventory(original)

    selected = (
        list(available)
        if channels is None
        else list(channels)
    )

    if not selected:
        raise ValueError("No channels selected")

    if any(
        type(c) is not int or c not in available
        for c in selected
    ):
        raise ValueError("Invalid channel selection")

    if len(set(selected)) != len(selected):
        raise ValueError("Duplicate channel selection")

    return available,sorted(selected)


def attribute_passage(
    midi_path,
    synth,
    mixed,
    start_frame,
    end_frame,
    *,
    channels=None,
    reconstruct=False,
    scratch_dir=None,
    executable=None,
    timeout_seconds=900,
):
    """Measure isolated MIDI channels over a selected passage.

    The mixed argument is a verified AnalyticalRealization.

    All frame intervals are half-open. Spectral estimates
    may include neighboring samples around window centers.

    Reconstruction is optional and restricted to complete
    channel selections and short passages.
    """

    midi_path = Path(midi_path).resolve()

    if (
        type(start_frame) is not int
        or type(end_frame) is not int
    ):
        raise ValueError("Integer frame boundaries required")

    evidence = mixed.cached.evidence
    rate = evidence.sample_rate

    if not 0 <= start_frame < end_frame <= evidence.frames:
        raise ValueError("Invalid passage extent")

    identity = mixed.identity

    # Confirm that the realization belongs to the selected
    # source and synthesis configuration.
    from midi_studio.audio.render_identity import (
        identify_dry_render,
        fingerprint_file,
    )

    expected = identify_dry_render(
        midi_path,
        synth,
        identity.renderer_version,
    )

    if expected.key != identity.key:
        raise ValueError("Mixed realization identity mismatch")

    if (
        fingerprint_file(mixed.audio_path).sha256
        != evidence.file_sha256
    ):
        raise ValueError("Mixed audio content changed")

    original = mido.MidiFile(midi_path)

    available,selected = select_channels(
        original,channels
    )

    complete = set(selected)==set(available)

    if reconstruct:

        if not complete:
            raise ValueError(
                "Reconstruction requires all channels"
            )

        if end_frame-start_frame > (
            MAX_RECONSTRUCTION_SECONDS*rate
        ):
            raise ValueError(
                "Reconstruction passage exceeds memory policy"
            )

    reference = measure_source(
        mixed.audio_path,
        start_frame,end_frame,rate,
    )

    if reconstruct:

        reference_samples = read_passage(
            mixed.audio_path,
            start_frame,end_frame,rate,
        )

        reconstructed = np.zeros_like(
            reference_samples
        )

    records = []

    with tempfile.TemporaryDirectory(
        prefix="midistudio-attribution-",
        dir=scratch_dir,
    ) as temporary:

        root = Path(temporary)

        renderer = AnalyticalRenderer(
            root/"cache",
            executable=executable,
            timeout_seconds=timeout_seconds,
        )

        if renderer_version(renderer.executable) != (
            identity.renderer_version
        ):
            raise ValueError(
                "Isolated renderer version differs"
            )

        if shutil.disk_usage(root).free < (
            2*evidence.file_bytes
        ):
            raise RuntimeError(
                "Insufficient temporary rendering space"
            )

        for channel in selected:

            source = root/f"channel-{channel:02d}.mid"

            isolate(original,channel).save(source)

            verify(
                original,
                mido.MidiFile(source),
                channel,
            )

            realization = renderer.realize(
                source,synth
            )

            if (
                realization.identity.renderer_version
                != identity.renderer_version
            ):
                raise ValueError(
                    "Isolated renderer version differs"
                )

            try:

                measurements = measure_source(
                    realization.audio_path,
                    start_frame,end_frame,rate,
                )

                if reconstruct:

                    reconstructed += read_passage(
                        realization.audio_path,
                        start_frame,end_frame,rate,
                    )

                records.append({
                    **available[channel],
                    **measurements,
                    "render_key":
                        realization.identity.key,
                    "derived_midi_sha256":
                        realization.identity.midi.sha256,
                    "audio_sha256":
                        realization.cached.evidence.file_sha256,
                    "render_seconds":
                        realization.rendering_seconds,
                    "duration_seconds":
                        realization.duration_seconds,
                })

            finally:

                entry = (
                    realization.audio_path.parent.resolve()
                )

                if root.resolve() not in entry.parents:
                    raise RuntimeError(
                        "Unexpected temporary cache path"
                    )

                shutil.rmtree(entry)
                source.unlink()

    total = sum(
        row["levels"]["energy"]
        for row in records
    )

    for row in records:

        row["isolated_energy_share"] = (
            row["levels"]["energy"]/total
            if total else None
        )

    records.sort(
        key=lambda row:(
            -row["levels"]["energy"],
            row["channel"],
        )
    )

    # Recheck input provenance after the complete operation.
    expected.verify_inputs()

    if (
        fingerprint_file(mixed.audio_path).sha256
        != evidence.file_sha256
    ):
        raise ValueError("Mixed audio changed during analysis")

    return {
        "source_render_key":identity.key,
        "source_midi_sha256":identity.midi.sha256,
        "mixed_audio_sha256":evidence.file_sha256,
        "sample_rate":rate,
        "start_frame":start_frame,
        "end_frame":end_frame,
        "available_channels":sorted(available),
        "selected_channels":selected,
        "complete_channel_selection":complete,
        "energy_share_basis":"selected_isolated_channels",
        "mixed":reference,
        "isolated_channels":records,
        "sum_isolated_energy":total,
        "reconstruction":(
            comparison(
                reference_samples,reconstructed
            )
            if reconstruct else None
        ),
    }
