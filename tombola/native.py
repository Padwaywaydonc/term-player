"""Python side of the native audio core (libtombola_core.so, built from native/).

NativeMixer has the same interface as synth.Mixer, so the engine can use
either: the native core renders 48 kHz stereo with the vendored resonator and
granular processor; the pure-Python mixer is the fallback when the library
isn't built. Calls go through ctypes.CDLL, which releases the interpreter lock
while C++ renders.
"""
import ctypes
import os
from array import array

from synth import CACHE_LIMIT, render_note

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "libtombola_core.so")
SAMPLE_RATE = 48000
CHANNELS = 2
BLOCK = 480                      # 10 ms; a multiple of the core's 48-frame chunk
TIMBRES = ("WARM", "GLASS", "SINE", "ORGAN", "SAW")
# The synth voice's 24 engines, in the order the voice registers them.
ENGINES = ("VA-VCF", "PHASE-D", "6OP-A", "6OP-B", "6OP-C", "TERRAIN", "STRINGS", "CHIP",
           "VA", "WAVESHP", "FM", "GRAIN", "ADDITIVE", "WAVETBL", "CHORDS", "SPEECH",
           "SWARM", "NOISE", "PARTICLE", "STRING", "MODAL", "KICK", "SNARE", "HIHAT")
EXCITERS = ("STRIKE", "BOW", "BLOW", "ALL")
SOURCES = ("ALL", "BALLS", "RINGS")
GRAIN_MODES = ("GRANULAR", "STRETCH", "DELAY", "SPECTRAL", "SCATTER")
WARP_CARRIERS = ("RINGS", "DRUMS", "SINE", "TRI", "SAW")   # the old WARP tab's carriers (settings migrate)
MOD_MODES = ("PHASE", "FREQ", "AMP")
GROUPS = {"balls": 0}


# BREAKS effects in the core's bit order (see native/breaks.h); the first four came first.
BREAK_FX = ("stutter", "reverse", "stop", "crush", "delay", "comb", "repeat", "scratch", "sweep", "fuzz",
            "loss", "tight", "pan")
BREAK_SEQ_MAX = 64


class TcParams(ctypes.Structure):     # mirrors Params in native/tombola_core.cc
    _fields_ = [("volume", ctypes.c_float), ("reverb", ctypes.c_float), ("ring_level", ctypes.c_float),
                ("ring_timbre", ctypes.c_int),
                ("res_model", ctypes.c_int), ("res_poly", ctypes.c_int),
                ("res_structure", ctypes.c_float), ("res_brightness", ctypes.c_float),
                ("res_damping", ctypes.c_float), ("res_position", ctypes.c_float),
                ("grain_level", ctypes.c_float), ("grain_density", ctypes.c_float),
                ("grain_size", ctypes.c_float), ("grain_position", ctypes.c_float),
                ("grain_pitch", ctypes.c_float), ("grain_spread", ctypes.c_float),
                ("grain_texture", ctypes.c_float), ("grain_feedback", ctypes.c_float),
                ("grain_freeze", ctypes.c_int), ("grain_source", ctypes.c_int), ("grain_mode", ctypes.c_int),
                ("synth_engine", ctypes.c_int), ("synth_harmonics", ctypes.c_float),
                ("synth_timbre", ctypes.c_float), ("synth_morph", ctypes.c_float),
                ("synth_decay", ctypes.c_float), ("synth_colour", ctypes.c_float),
                ("ring_engine", ctypes.c_int), ("ring_harmonics", ctypes.c_float),
                ("ring_timbre2", ctypes.c_float), ("ring_morph", ctypes.c_float),
                ("phys_exciter", ctypes.c_int), ("phys_geometry", ctypes.c_float),
                ("phys_brightness", ctypes.c_float), ("phys_damping", ctypes.c_float),
                ("phys_position", ctypes.c_float), ("phys_space", ctypes.c_float),
                ("warp_carrier", ctypes.c_int), ("warp_algo", ctypes.c_float), ("warp_timbre", ctypes.c_float),
                ("warp_drive", ctypes.c_float), ("warp_mix", ctypes.c_float), ("warp_note", ctypes.c_float),
                ("drum_play", ctypes.c_int), ("drum_bpm", ctypes.c_float), ("drum_x", ctypes.c_float),
                ("drum_y", ctypes.c_float), ("drum_chaos", ctypes.c_float), ("drum_density", ctypes.c_float * 3),
                ("drum_level", ctypes.c_float), ("drum_tone", ctypes.c_float), ("drum_decay", ctypes.c_float),
                ("drum_note", ctypes.c_float),
                ("mod_mode", ctypes.c_int), ("mod_rate", ctypes.c_float), ("mod_shape", ctypes.c_float),
                ("mod_slope", ctypes.c_float), ("mod_smooth", ctypes.c_float), ("mod_shift", ctypes.c_float),
                ("mod_target", ctypes.c_int * 4), ("mod_depth", ctypes.c_float * 4),
                ("bpm", ctypes.c_float), ("ball_ratio", ctypes.c_float), ("drum_ratio", ctypes.c_float),
                ("mod_ratio", ctypes.c_float), ("quant", ctypes.c_int), ("mod_cycle", ctypes.c_float),
                ("bus_on", ctypes.c_float * 6), ("radio_level", ctypes.c_float), ("radio_paused", ctypes.c_int),
                ("grain_wash", ctypes.c_float),
                ("break_on", ctypes.c_float), ("break_level", ctypes.c_float), ("break_ratio", ctypes.c_float),
                ("break_beats", ctypes.c_float), ("break_slices", ctypes.c_int), ("break_repitch", ctypes.c_int),
                ("break_pitch", ctypes.c_float), ("break_jump", ctypes.c_float), ("break_stutter", ctypes.c_float),
                ("break_reverse", ctypes.c_float), ("break_stop", ctypes.c_float), ("break_crush", ctypes.c_float),
                ("break_filter", ctypes.c_float), ("break_gate", ctypes.c_float),
                *((f"break_{k}", ctypes.c_float) for k in BREAK_FX[4:] + ("fill", "kick")),
                ("break_only", ctypes.c_int), ("break_seq_mode", ctypes.c_int), ("break_seq_len", ctypes.c_int),
                ("fx_type", ctypes.c_int * 3), ("fx_in", ctypes.c_int * 3), ("fx_mix", ctypes.c_float * 3),
                ("fx_p1", ctypes.c_float * 3), ("fx_p2", ctypes.c_float * 3), ("fx_p3", ctypes.c_float * 3),
                ("fx_note", ctypes.c_float)]
BUSES = ("balls", "rings", "grains", "drums", "fx", "radio")        # order of bus_on in the core
# FX tab slot types (index = the core's FxType) and sources (bit = the core's source order).
FX_TYPES = ("OFF", "REVERB", "DELAY", "CHORUS", "SHIMMER", "FILTER", "WARP", "CRUSH")
FX_SOURCES = ("BALLS", "RINGS", "GRAINS", "DRUMS", "BREAKS", "RADIO")


def load():
    """The core library, or None when it isn't built (or won't load)."""
    try:
        lib = ctypes.CDLL(LIB)
    except OSError:
        return None
    try:
        lib.tc_params_size.restype = ctypes.c_int
        if lib.tc_params_size() != ctypes.sizeof(TcParams):
            return None                  # built from another version: rebuild (cd native && make)
    except AttributeError:
        return None
    lib.tc_create.restype = ctypes.c_void_p
    lib.tc_destroy.argtypes = [ctypes.c_void_p]
    lib.tc_set_params.argtypes = [ctypes.c_void_p, ctypes.POINTER(TcParams)]
    lib.tc_strike.argtypes = [ctypes.c_void_p, ctypes.c_float, ctypes.c_float]
    lib.tc_play.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float), ctypes.c_int,
                            ctypes.c_float, ctypes.c_int, ctypes.c_int]
    lib.tc_set_rings.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                 ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float)]
    lib.tc_render.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int16), ctypes.c_int]
    lib.tc_render.restype = ctypes.c_int
    for name in ("tc_synth_hit", "tc_physical_hit"):
        getattr(lib, name).argtypes = [ctypes.c_void_p, ctypes.c_float, ctypes.c_float]
    lib.tc_seq_create.restype = ctypes.c_void_p
    lib.tc_seq_create.argtypes = [ctypes.c_uint]
    lib.tc_seq_destroy.argtypes = [ctypes.c_void_p]
    lib.tc_seq_next.argtypes = [ctypes.c_void_p, ctypes.c_float, ctypes.c_int]
    lib.tc_seq_next.restype = ctypes.c_float
    lib.tc_grains.argtypes = [ctypes.c_void_p]
    lib.tc_grains.restype = ctypes.c_long
    lib.tc_voices.argtypes = [ctypes.c_void_p]
    lib.tc_voices.restype = ctypes.c_int
    lib.tc_mods.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float)]
    lib.tc_drum_step.argtypes = [ctypes.c_void_p]
    lib.tc_drum_step.restype = ctypes.c_int
    lib.tc_drum_levels.argtypes = [ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.POINTER(ctypes.c_uint8)]
    lib.tc_radio_push.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    lib.tc_radio_push.restype = ctypes.c_int
    lib.tc_radio_clear.argtypes = [ctypes.c_void_p]
    lib.tc_radio_queued.argtypes = [ctypes.c_void_p]
    lib.tc_radio_queued.restype = ctypes.c_float
    lib.tc_beats.argtypes = [ctypes.c_void_p]
    lib.tc_beats.restype = ctypes.c_double
    lib.tc_break_tempo.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(ctypes.c_float)]
    lib.tc_break_tempo.restype = ctypes.c_float
    lib.tc_break_hits.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int),
                                  ctypes.POINTER(ctypes.c_uint8), ctypes.c_int]
    lib.tc_break_hits.restype = ctypes.c_int
    lib.tc_break_load.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int),
                                  ctypes.POINTER(ctypes.c_uint8), ctypes.c_int]
    lib.tc_break_pad.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    for name in ("tc_break_seq_set", "tc_break_seq_get"):
        getattr(lib, name).argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
    for name in ("tc_break_slice", "tc_break_fx"):
        getattr(lib, name).argtypes = [ctypes.c_void_p]
        getattr(lib, name).restype = ctypes.c_int
    lib.tc_break_step.argtypes = [ctypes.c_void_p]
    lib.tc_break_step.restype = ctypes.c_long
    return lib


def break_tempo(lib, pcm):
    """(bpm, repeat period in seconds or 0) of 48 kHz stereo s16 bytes."""
    loop = ctypes.c_float(0)
    bpm = lib.tc_break_tempo(pcm, len(pcm) // 4, ctypes.byref(loop))
    return bpm, loop.value


def break_hits(lib, pcm, most=64):
    """[(frame, kind)] drum hits of 48 kHz stereo s16 bytes; kind bits 1 kick, 2 snare."""
    pos, kind = (ctypes.c_int * most)(), (ctypes.c_uint8 * most)()
    n = lib.tc_break_hits(pcm, len(pcm) // 4, pos, kind, most)
    return [(pos[i], kind[i]) for i in range(n)]


class GrainSettings:
    """What the engine sets on mixer.cloud; read into TcParams every block."""

    def __init__(self):
        self.level, self.density, self.size, self.position = 0.4, 0.3, 0.12, 0.3
        self.pitch, self.texture, self.spread, self.feedback = 0, 0.7, 0.3, 0.0
        self.freeze = False
        self.mode = "GRANULAR"

    @property
    def count(self):                  # set by NativeMixer after each render
        return getattr(self, "_count", 0)


class NativeMixer:
    sample_rate, channels, block = SAMPLE_RATE, CHANNELS, BLOCK
    SOURCES = SOURCES
    name = "native"

    def __init__(self, lib):
        self.lib = lib
        self.handle = lib.tc_create()
        self.cloud = GrainSettings()
        self.wet, self.volume, self.bed = 0.4, 0.7, 0.0
        self.ring_timbre, self.grain_source = "WARM", "ALL"
        self.res = dict(model=0, poly=4, structure=0.25, brightness=0.55, damping=0.5, position=0.3)
        self.synth = dict(engine=8, harmonics=0.5, timbre=0.5, morph=0.5, decay=0.5, colour=0.5)
        self.ring_synth = dict(engine=-1, harmonics=0.5, timbre=0.5, morph=0.5)      # -1: built-in timbres
        self.physical = dict(exciter=0, geometry=0.5, brightness=0.5, damping=0.5, position=0.3, space=0.3)
        self.fx = dict(types=(0, 0, 0), ins=(0, 0, 0), mix=(0.0, 0.0, 0.0), p1=(0.5,) * 3, p2=(0.5,) * 3,
                       p3=(0.5,) * 3, note=48.0)
        self.drums = dict(play=0, bpm=120.0, x=0.5, y=0.5, chaos=0.0, density=(0.5, 0.5, 0.5), level=0.7,
                          tone=0.5, decay=0.5, note=28.0)
        self.mods = dict(mode=0, rate=0.2, shape=0.5, slope=0.5, smooth=0.5, shift=0.5,
                         targets=(0, 0, 0, 0), depths=(0.0, 0.0, 0.0, 0.0))
        self.clock = dict(bpm=112.0, ball_ratio=1.0, drum_ratio=1.0, mod_ratio=1.0, quant=0, mod_cycle=0.0)
        self.buses = {b: 1.0 for b in BUSES}
        self.radio_level = 0.5
        self.radio_paused = False
        # BREAKS: on 0/1, ratio = its CLK, beats in the loop, chances 0..1, filter -1..1, gate 0..1,
        # only 0 all / 1 kicks / 2 snares, seq_mode 0 off / 1 play / 2 record
        self.breaks = dict(on=0.0, level=0.7, ratio=1.0, beats=4.0, slices=16, repitch=0, pitch=0.0, jump=0.0,
                           **{k: 0.0 for k in BREAK_FX}, filter=0.0, gate=1.0, fill=0.0, kick=0.0,
                           only=0, seq_mode=0, seq_len=16)
        self.cache = {}
        self._params = TcParams()
        self._out = (ctypes.c_int16 * (BLOCK * CHANNELS))()

    def __del__(self):
        if getattr(self, "handle", None):
            self.lib.tc_destroy(self.handle)
            self.handle = None

    # --- the synth.Mixer interface -------------------------------------------------
    def note(self, midi, instr, attack_ms, release_s):
        key = (midi, instr, attack_ms, release_s)
        buf = self.cache.get(key)
        if buf is None:
            if len(self.cache) >= CACHE_LIMIT:
                self.cache.clear()
            buf = self.cache[key] = array("f", render_note(midi, instr, attack_ms, release_s, SAMPLE_RATE))
        return buf

    def trigger(self, samples, gain, group=None, poly=None):
        data = samples if isinstance(samples, array) and samples.typecode == "f" else array("f", samples)
        ptr = (ctypes.c_float * len(data)).from_buffer(data)
        self.lib.tc_play(self.handle, ptr, len(data), gain, GROUPS.get(group, -1), poly or 0)

    def strike(self, midi, strength):
        """A ball hitting the resonator: strength sets the exciter level."""
        self.lib.tc_strike(self.handle, float(midi), float(strength))

    def synth_hit(self, midi, strength):
        """A ball hitting with the synth voice: pings its low-pass gate."""
        self.lib.tc_synth_hit(self.handle, float(midi), float(strength))

    def physical_hit(self, midi, strength):
        """A ball exciting the physical-modelling voice (strike, bow or blow)."""
        self.lib.tc_physical_hit(self.handle, float(midi), float(strength))

    def set_rings(self, targets):
        n = min(4, len(targets))
        midis = (ctypes.c_float * 4)(*[m for m, _ in targets[:n]], *[0.0] * (4 - n))
        gains = (ctypes.c_float * 4)(*[g for _, g in targets[:n]], *[0.0] * (4 - n))
        self.lib.tc_set_rings(self.handle, n, midis, gains)

    @property
    def grain_count(self):
        return self.lib.tc_grains(self.handle)

    def active(self):
        return self.lib.tc_voices(self.handle)

    def mod_values(self):
        """The four MODS lanes' latest values, -1..1."""
        out = (ctypes.c_float * 4)()
        self.lib.tc_mods(self.handle, out)
        return list(out)

    def beats(self):
        """The master clock: beats since the core started."""
        return self.lib.tc_beats(self.handle)

    def radio_push(self, pcm):
        """Queue 48 kHz stereo s16 bytes; returns how many bytes were taken (0: buffer full)."""
        return 4 * self.lib.tc_radio_push(self.handle, pcm, len(pcm) // 4)

    def radio_clear(self):
        self.lib.tc_radio_clear(self.handle)

    def radio_queued(self):
        """Seconds of radio queued."""
        return self.lib.tc_radio_queued(self.handle)

    def break_load(self, pcm, slices):
        """Load a break: 48 kHz stereo s16 bytes of its loop region, and its slices as
        [(start frame, kind)] (kind bits: 1 kick, 2 snare)."""
        n = len(slices)
        starts = (ctypes.c_int * n)(*(int(a) for a, _ in slices))
        kinds = (ctypes.c_uint8 * n)(*(int(k) for _, k in slices))
        self.lib.tc_break_load(self.handle, pcm, len(pcm) // 4, starts, kinds, n)

    def break_pad(self, slice_, record=False, stutter=False):
        self.lib.tc_break_pad(self.handle, slice_, int(record), int(stutter))

    def break_seq(self, seq=None):
        """The sequence (BREAK_SEQ_MAX slices, -1 = in order); with seq, replace it first."""
        arr = (ctypes.c_int * BREAK_SEQ_MAX)()
        if seq is not None:
            arr[:] = (list(seq) + [-1] * BREAK_SEQ_MAX)[:BREAK_SEQ_MAX]
            self.lib.tc_break_seq_set(self.handle, arr)
        self.lib.tc_break_seq_get(self.handle, arr)
        return list(arr)

    def break_slice(self):
        """(slice playing now or -1, effect bits in BREAK_FX order, 8192 = muted)."""
        return self.lib.tc_break_slice(self.handle), self.lib.tc_break_fx(self.handle)

    def break_step(self):
        return self.lib.tc_break_step(self.handle)

    def drum_step(self):
        return self.lib.tc_drum_step(self.handle)

    def drum_levels(self, x, y):
        """The drum map at x, y (0..1): [kick, snare, hats] levels 0..255 for each of 32 steps."""
        out = (ctypes.c_uint8 * 96)()
        self.lib.tc_drum_levels(self.handle, x, y, out)
        return [list(out[i * 32:(i + 1) * 32]) for i in range(3)]

    def render(self, n=BLOCK):
        """n frames of interleaved stereo s16 (n is rounded to the core's 48-frame chunks)."""
        p, c, r = self._params, self.cloud, self.res
        p.volume, p.reverb, p.ring_level = self.volume, self.wet, self.bed
        p.ring_timbre = TIMBRES.index(self.ring_timbre) if self.ring_timbre in TIMBRES else 0
        p.res_model, p.res_poly = r["model"], r["poly"]
        p.res_structure, p.res_brightness = r["structure"], r["brightness"]
        p.res_damping, p.res_position = r["damping"], r["position"]
        p.grain_level, p.grain_density = c.level, c.density
        p.grain_size = max(0.0, min(1.0, (c.size - 0.02) / 0.48))          # 20..500 ms -> 0..1
        p.grain_position, p.grain_pitch = c.position, float(c.pitch)
        p.grain_spread, p.grain_texture, p.grain_feedback = c.spread, c.texture, c.feedback
        p.grain_freeze = int(bool(c.freeze))
        p.grain_source = SOURCES.index(self.grain_source) if self.grain_source in SOURCES else 0
        p.grain_mode = GRAIN_MODES.index(c.mode) if c.mode in GRAIN_MODES else 0
        s, rs, ph = self.synth, self.ring_synth, self.physical
        p.synth_engine, p.synth_harmonics, p.synth_timbre = s["engine"], s["harmonics"], s["timbre"]
        p.synth_morph, p.synth_decay, p.synth_colour = s["morph"], s["decay"], s["colour"]
        p.ring_engine, p.ring_harmonics = rs["engine"], rs["harmonics"]
        p.ring_timbre2, p.ring_morph = rs["timbre"], rs["morph"]
        p.phys_exciter, p.phys_geometry, p.phys_brightness = ph["exciter"], ph["geometry"], ph["brightness"]
        p.phys_damping, p.phys_position, p.phys_space = ph["damping"], ph["position"], ph["space"]
        f, d, m = self.fx, self.drums, self.mods
        p.fx_type[:], p.fx_in[:], p.fx_mix[:] = f["types"], f["ins"], f["mix"]
        p.fx_p1[:], p.fx_p2[:], p.fx_p3[:], p.fx_note = f["p1"], f["p2"], f["p3"], f["note"]
        p.drum_play, p.drum_bpm, p.drum_x, p.drum_y, p.drum_chaos = d["play"], d["bpm"], d["x"], d["y"], d["chaos"]
        p.drum_density[:] = d["density"]
        p.drum_level, p.drum_tone, p.drum_decay, p.drum_note = d["level"], d["tone"], d["decay"], d["note"]
        p.mod_mode, p.mod_rate, p.mod_shape, p.mod_slope = m["mode"], m["rate"], m["shape"], m["slope"]
        p.mod_smooth, p.mod_shift = m["smooth"], m["shift"]
        p.mod_target[:], p.mod_depth[:] = m["targets"], m["depths"]
        k = self.clock
        p.bpm, p.ball_ratio, p.drum_ratio, p.mod_ratio = k["bpm"], k["ball_ratio"], k["drum_ratio"], k["mod_ratio"]
        p.quant, p.mod_cycle = k["quant"], k["mod_cycle"]
        p.bus_on[:] = [self.buses[b] for b in BUSES]
        p.radio_level, p.radio_paused = self.radio_level, int(self.radio_paused)
        p.grain_wash = getattr(c, "wash", 0.0)
        for key, value in self.breaks.items():
            setattr(p, f"break_{key}", value)
        self.lib.tc_set_params(self.handle, ctypes.byref(p))
        n = n // 48 * 48
        out = self._out if n == BLOCK else (ctypes.c_int16 * (n * CHANNELS))()
        done = self.lib.tc_render(self.handle, out, n)
        c._count = self.grain_count
        return bytes(memoryview(out).cast("B")[:done * CHANNELS * 2])


class RandomSource:
    """The deja-vu random sequence behind the RANDOM chord loop (values in [0, 1))."""

    def __init__(self, lib, seed=1):
        self.lib = lib
        self.handle = lib.tc_seq_create(seed)

    def next(self, deja_vu, length):
        return self.lib.tc_seq_next(self.handle, deja_vu, length)

    def __del__(self):
        if getattr(self, "handle", None):
            self.lib.tc_seq_destroy(self.handle)
            self.handle = None
