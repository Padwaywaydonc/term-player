"""The FX tab: three parallel effect slots, each fed by any of the sources.

Each slot has a TYPE, IN (which sources it hears: digits 1-6 toggle balls,
rings, grains, drums, breaks, radio on the slot under the cursor, 7 all or
none), MIX and three knobs whose names and help follow the TYPE. REVERB,
DELAY, CHORUS and SHIMMER are sends (added to the dry sound); FILTER, WARP and
CRUSH replace what they take, so their MIX is dry/wet. The DSP is in
native/fx.h; native only.
"""
from native import FX_SOURCES, FX_TYPES
from params import (FX_DIVISIONS, FX_FILTERS, FX_IN, FX_INTERVALS, FX_KNOBS, FX_LETTERS, FX_SLOTS,
                    WARP_ALGOS, fx_pick)

ALL_SOURCES = len(FX_IN) - 1
# ? help for each TYPE's three knobs (OFF and unused knobs say so).
KNOB_HELP = {
    "REVERB": ("How long the room rings", "Dark (high) or bright (low) tail", "Smooth (high) or grainy echoes"),
    "DELAY": ("Echo time in steps of the master clock", "How many times it repeats: top nearly forever",
              "Darker (low) or brighter (high) repeats"),
    "CHORUS": ("How much the copies drift: wider and wobblier", "Not used by CHORUS", "Not used by CHORUS"),
    "SHIMMER": ("The interval the echoes climb by", "How long the shimmer rings",
                "How often it climbs again: high = endless rising pad"),
    "FILTER": ("Where the filter cuts", "Resonance: a ringing peak at the cutoff",
               "Low-pass (warm), band-pass (thin) or high-pass (airy)"),
    "WARP": ("Effect type: blend, fold, ring mod ... robot voice at top", "Main control of the warp type",
             "Grit: cleaner (low) ... dirtier (high)"),
    "CRUSH": ("Fewer bits: grittier steps", "Lower sample rate: aliasing, digital crunch", "Saturation before it"),
    "OFF": ("Pick a TYPE first", "Pick a TYPE first", "Pick a TYPE first"),
}


def slot_of(key):
    """'a', 'b' or 'c' for an FX setting's key (fain, fbp2 ...), else None."""
    return key[1] if len(key) > 2 and key[0] == "f" and key[1] in FX_SLOTS and key[2:] in (
        "type", "in", "mix", "p1", "p2", "p3") else None


def relabel(params):
    """Name each slot's knobs after its TYPE (A SIZE, B TIME ...) and give them their help."""
    for s in FX_SLOTS:
        kind = params[f"f{s}type"].value
        for k, (name, text) in enumerate(zip(FX_KNOBS[kind], KNOB_HELP[kind]), 1):
            p = params[f"f{s}p{k}"]
            p.label, p.help = f"{s.upper()} {name}", text


def mask(param):
    return FX_IN.index(param.value)


def toggle(params, slot, n):
    """Digit n on the FX page: 1-6 flip that source on the slot, 7 all of them (or none)."""
    p = params[f"f{slot}in"]
    if 1 <= n <= len(FX_SOURCES):
        p.index = mask(p) ^ (1 << (n - 1))
    elif n == len(FX_SOURCES) + 1:
        p.index = 0 if mask(p) == ALL_SOURCES else ALL_SOURCES
    else:
        return None
    return p


def native_settings(params, note):
    """The mixer's fx dict for the core."""
    pc = lambda key: params[key].value / 100
    return dict(types=tuple(FX_TYPES.index(params[f"f{s}type"].value) for s in FX_SLOTS),
                ins=tuple(mask(params[f"f{s}in"]) for s in FX_SLOTS),
                mix=tuple(pc(f"f{s}mix") for s in FX_SLOTS),
                p1=tuple(pc(f"f{s}p1") for s in FX_SLOTS), p2=tuple(pc(f"f{s}p2") for s in FX_SLOTS),
                p3=tuple(pc(f"f{s}p3") for s in FX_SLOTS), note=note)


def detail(params, s):
    """What a slot's main knob is set to, in words: 1/8. for DELAY, +12 for SHIMMER ..."""
    kind, p1, p3 = (params[f"f{s}{k}"].value for k in ("type", "p1", "p3"))
    if kind == "DELAY":
        return fx_pick(p1, FX_DIVISIONS)
    if kind == "SHIMMER":
        return fx_pick(p1, FX_INTERVALS)
    if kind == "FILTER":
        return fx_pick(p3, FX_FILTERS)
    if kind == "WARP":
        a = p1 / 100
        return WARP_ALGOS[len(WARP_ALGOS) - 1 if a >= 0.725 else min(len(WARP_ALGOS) - 2, round(a * 8))]
    return ""


def banner(engine):
    """(title, cells) for FX: each slot's type, its detail and its sources, lit when it sounds."""
    if not engine.native:
        return "FX 48K ONLY", []
    params = engine.params
    cells = []
    for s in FX_SLOTS:
        kind = params[f"f{s}type"].value
        text = " ".join(t for t in (s.upper(), kind, detail(params, s), params[f"f{s}in"].value) if t)
        cells.append((text, kind != "OFF" and params[f"f{s}mix"].value > 0, False))
    return ("FX" if engine.tab_on("FX") else "FX OFF"), cells


def letters_help():
    return " ".join(f"{n}={c}" for n, c in enumerate(FX_LETTERS, 1))
