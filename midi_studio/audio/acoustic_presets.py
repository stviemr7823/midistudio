"""Initial acoustic profiles; values are native FluidSynth units."""
from types import MappingProxyType

ACOUSTIC_PRESETS = MappingProxyType({
    "Recital room (recommended width)": (0.25, 0.65, 0.50, 0.25),
    "Chamber hall (recommended width)": (0.45, 0.45, 0.65, 0.45),
    "Concert hall (recommended width)": (0.70, 0.35, 0.80, 0.65),
    "Cathedral (recommended width)": (0.90, 0.20, 0.80, 0.80),
})
