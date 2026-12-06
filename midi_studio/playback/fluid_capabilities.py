"""Read-only FluidSynth symbol discovery; owns no native resources."""
from dataclasses import dataclass
import ctypes

GROUPS = {
    "diagnostics": ("fluid_synth_get_cpu_load", "fluid_synth_get_active_voice_count", "fluid_synth_get_polyphony", "fluid_synth_get_gain"),
    "reverb_groups": tuple("fluid_synth_set_reverb_group_" + n for n in ("roomsize", "damp", "width", "level")) + ("fluid_synth_reverb_on",),
    "chorus_groups": tuple("fluid_synth_set_chorus_group_" + n for n in ("nr", "level", "speed", "depth", "type")) + ("fluid_synth_chorus_on",),
    "controllers": ("fluid_synth_cc", "fluid_synth_get_cc", "fluid_synth_pitch_bend", "fluid_synth_get_pitch_bend"),
    "generators": ("fluid_synth_set_gen", "fluid_synth_get_gen"),
    "rendering": ("fluid_synth_write_float", "fluid_synth_process"),
    "ladspa_interface": ("fluid_synth_get_ladspa_fx",),
}

@dataclass(frozen=True)
class FluidCapabilities:
    version: str | None
    symbols: frozenset[str]

    def supports(self, group: str) -> bool:
        return all(name in self.symbols for name in GROUPS[group])

    def report(self) -> dict:
        return {"version": self.version, "groups": {
            group: {"available": self.supports(group),
                    "missing": [n for n in names if n not in self.symbols]}
            for group, names in GROUPS.items()}}


def discover(lib) -> FluidCapabilities:
    if lib is None:
        return FluidCapabilities(None, frozenset())
    version = None
    fn = getattr(lib, "fluid_version_str", None)
    if fn is not None:
        fn.argtypes = []
        fn.restype = ctypes.c_char_p
        raw = fn()
        if raw:
            version = raw.decode("utf-8", errors="replace")
    symbols = frozenset(n for names in GROUPS.values() for n in names
                        if callable(getattr(lib, n, None)))
    return FluidCapabilities(version, symbols)
