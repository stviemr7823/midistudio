"""FluidSynth 2.x effect configuration, without native resource ownership."""
import ctypes as C

GROUPS = {
    "reverb": (("roomsize", "room_size", C.c_double),
               ("damp", "damping", C.c_double),
               ("width", "width", C.c_double),
               ("level", "level", C.c_double)),
    "chorus": (("nr", "voices", C.c_int),
               ("level", "level", C.c_double),
               ("speed", "speed_hz", C.c_double),
               ("depth", "depth_ms", C.c_double),
               ("type", None, C.c_int)),
}

def names(effect):
    return [f"fluid_synth_set_{effect}_group_{suffix}" for suffix, _, _ in GROUPS[effect]] + [f"fluid_synth_{effect}_on"]

def bind_effects(lib):
    for effect, fields in GROUPS.items():
        signatures = [(name, [C.c_void_p, C.c_int, typ], C.c_int)
                      for name, (_, _, typ) in zip(names(effect), fields)]
        signatures += [(names(effect)[-1], [C.c_void_p, C.c_int, C.c_int], C.c_int),
                       (f"fluid_synth_set_{effect}_on", [C.c_void_p, C.c_int], None),
                       (f"fluid_synth_set_{effect}", [C.c_void_p] + [typ for _, _, typ in fields], C.c_int)]
        for name, args, result in signatures:
            fn = getattr(lib, name, None)
            if fn is not None:
                fn.argtypes = args
                fn.restype = result

def checked(fn, name, *args):
    rc = fn(*args)
    if rc != 0:
        raise RuntimeError(f"FluidSynth effect {name} failed: {rc}; settings may be partially applied")

def apply_effects(lib, synth, config):
    errors = []
    for effect, fields in GROUPS.items():
        cfg = getattr(config, effect)
        values = [getattr(cfg, attr) if attr else 0 for _, attr, _ in fields]
        modern = names(effect)
        try:
            if all(callable(getattr(lib, n, None)) for n in modern):
                for n, value in zip(modern, values + [int(cfg.enabled)]):
                    checked(getattr(lib, n), n, synth, -1, value)
            else:
                setter = f"fluid_synth_set_{effect}"
                enable = setter + "_on"
                if not all(callable(getattr(lib, n, None)) for n in (setter, enable)):
                    raise RuntimeError(f"FluidSynth {effect} API unavailable")
                checked(getattr(lib, setter), setter, synth, *values)
                getattr(lib, enable)(synth, int(cfg.enabled))
        except RuntimeError as exc:
            errors.append(str(exc))
    if errors:
        raise RuntimeError("; ".join(errors))
