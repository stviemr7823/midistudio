# Baseline V — Musical Preparation, Acoustic Processing and Rendering

## Scope

Parent: Baseline IV (`e3ccf644b27b8eb6cab4ff82c6d70b2a3cdc000c`).

- Musical analysis, persistent evidence, musician-oriented reporting and optional LM review.
- Rhythmic, melodic and harmonic visualizations, including streaming harmonic display.
- Working MIDI copies, metadata editing, saving and reversion.
- FluidSynth resource lifecycle, native effects and acoustic presets.
- Optional LADSPA processing: alternative reverberation, filters, equalization, compression and limiting; independent reverb and insert configuration; persistent settings.
- Production WAV, FLAC and MP3 export, floating-point WAV diagnostics and isolation of the dry analytical cache.

## Qualification

V.1: 99 candidate Python files passed syntax and integrity checks. V.2: 137 discovered regression modules, 1,289 executed tests, all passed; candidate hashes unchanged; operation exit 0. Tests were run against an isolated snapshot with network isolation. FS04L.9b: 200 targeted tests passed; the audit exit discrepancy arose from an expected-count mismatch. FS04L.8b.4b: eight production exports and six acceptance checks passed, including cancellation and WAV sample-peak limiting.

Native experiments were performed on the development Linux host with FluidSynth 2.4.8. The native LADSPA combined stress trial achieved a -6 dBFS sample-peak ceiling with no overload samples. FLAC and MP3 export were exercised, but active limiting in those formats under overload was not independently established.

## Limits and deferred work

- Apple Silicon distribution and native compatibility remain unqualified.
- Subjective listening quality, exhaustive live playback scenarios and direct live/offline acoustic equivalence remain unqualified.
- Adaptive reverb tails, live parameter changes, named custom LADSPA presets and latency compensation remain deferred.
- Native reverb/chorus returns may bypass LADSPA limiting; sample-peak protection is not true-peak protection.
- Existing GLib/SDL3 warnings did not block the qualified native exports.
- Further MIDI performance editing belongs to FS05; this baseline does not claim those planned features.

The additional local MIDI specimen SandOria.mid is excluded. No secrets, settings, caches or generated audio are included in the new commit.
