# MidiStudio Baseline XI

## Musical Notation and Analytical Illustration

Date: December 8, 2026
Parent: Baseline X
Status: Testing baseline

## Purpose

Establish a lightweight, read-only musical notation
component for deterministic musical analysis,
graphical illustration and LM-assisted musical inquiry.

## Established capabilities

- Immutable musical notation representation.
- Noto Music and QPainter notation rendering.
- MIDI-derived single-part and multi-part passages.
- Conservative deterministic rhythmic reconstruction.
- Exact harmonic snapshots preserving octave placement.
- Key-aware pitch spelling.
- Validated LM notation requests.
- Revision-bound local notation attachments.
- Inline musical illustrations in the chat transcript.
- Shared musical drawing primitives.
- Bounded musical glyph outline caching.
- Refined scrolling grand-staff harmony visualization.
- Package-relative font and license resources.

## Architectural principles

The LM requests musical material by its location
within the composition. Deterministic extraction
provides the musical evidence and graphical attachment.

Notation rendering requires neither LM-generated
graphics nor MusicXML conversion.

Existing streaming harmonic analysis and playback
synchronization remain separate from drawing.

## Qualification

- NR01: Graphical notation prototype.
- NR02: Deterministic musical extraction.
- NR03: Musical inquiry integration.
- NR04: Shared notation and harmony visualization.
- XI.2: Font packaging and source consolidation.

XI.2 reported 174 passed tests and eight passed
subtests. Live LM harmonic illustration and static
harmony viewport rendering were demonstrated.

## Known limitations

- MIDI-derived rhythmic notation is inferred and
  is not an authoritative reproduction of a score.
- Cross-bar ties, triplets and independent overlapping
  voices remain incompletely supported.
- Reliable melodic identification remains unresolved.
- Audio-assisted analysis is deferred.
- Dynamic transcript image resizing is deferred.
- Sustained playback performance and adaptive staff
  stability have not been formally benchmarked.
- Wheel construction and macOS bundle execution
  remain unqualified.

## Distribution

Noto Music is bundled with its accompanying
SIL Open Font License, version 1.1.

Font resources reside in midi_studio/data/fonts/.

## Deferred research

Melodic identification using combined MIDI and
rendered audio evidence.

MusicXML editing and comprehensive engraving are
outside the scope of this baseline.
