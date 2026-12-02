"""The BREAKS page's own keys and views: the break chooser and the slice banner.

The chooser (l, Enter or /) lists the catalog and every other cached break,
each marked cached (✓), downloading (↓), not found (✗) or not fetched yet (·),
with its tempo once known. Arrows move, typing filters, Enter loads the row
(or, when nothing matches, searches YouTube for what was typed), Esc closes.
"""
import random

import breaks as breaks_mod
import native
from clock import BEATS_PER_BAR

STEPS = {b"<": -1, b",": -1, b">": 1, b".": 1}     # previous / next cached break
PAD_KEYS = b"1234qwerasdfzxcv"          # pads 1-16, four rows of the keyboard
PAD_SHIFT = b"!@#$QWERASDFZXCV"         # ... shifted: the same slice, stuttered
SEQ_GLYPHS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!?"
LIST_MARKS = {"CACHED": "✓", "FETCHING": "↓", "FAILED": "✗", "": "·"}
BREAK_GLYPHS = ((64, "≈"), (1, "≡"), (2, "◂"), (4, "↓"), (128, "~"), (8, "#"), (512, "!"), (32, "‡"),
                (16, "∴"), (256, "▾"), (1024, "%"), (2048, "'"), (4096, "↔"))   # effect bits, see FX
MAX_TYPED = 200


def page_key(data, i, engine, menu):
    """The BREAKS page's own keys; the index after the key, or None when it's an ordinary key.
    Pad mode (p) takes the pad keys first: q, r, s ... play slices then, they don't quit or roll."""
    byte = data[i:i + 1]
    if menu.pads:
        if byte and byte in PAD_KEYS:
            engine.pad(PAD_KEYS.index(byte))
            return i + 1
        if byte and byte in PAD_SHIFT:
            engine.pad(PAD_SHIFT.index(byte), stutter=True)
            return i + 1
        if byte == b"p" or (byte == b"\x1b" and not data.startswith(b"\x1b[", i)):
            menu.pads = False
            return i + 1
    if byte in (b"/", b"l", b"\r"):
        open_list(menu, engine)
    elif byte in STEPS:
        engine.load_break(step=STEPS[byte])
    elif byte == b"p":
        menu.pads = True
    elif byte == b"e":                           # SLICER / FX knobs
        engine.params["bview"].nudge(1)
        menu.focus(engine.params["bview"])
    elif byte == b"g":
        engine.generate_seq()
    elif byte in (b"\x7f", b"\x08"):
        engine.clear_seq()
    else:
        return None
    return i + 1


def filtered(engine, text):
    """Chooser rows matching every typed word (all of them when nothing is typed)."""
    words = text.lower().split()
    return [n for n in engine.breaks.entries() if all(w in n.lower() for w in words)]


def open_list(menu, engine):
    """Open the chooser on the break playing now."""
    names = filtered(engine, "")
    current = engine.breaks.name
    menu.break_list = {"sel": names.index(current) if current in names else 0, "sbuf": ""}


def list_key(data, i, engine, menu):
    """One key in the open chooser. Returns the index after it."""
    lst = menu.break_list
    rows = filtered(engine, lst["sbuf"])
    if data.startswith(b"\x1b[A", i) or data.startswith(b"\x1b[B", i):
        step = -1 if data[i + 2:i + 3] == b"A" else 1
        lst["sel"] = max(0, min(len(rows) - 1, lst["sel"] + step)) if rows else 0
        return i + 3
    if data.startswith(b"\x1b[5~", i) or data.startswith(b"\x1b[6~", i):        # page up / down
        step = -10 if data[i + 2:i + 3] == b"5" else 10
        lst["sel"] = max(0, min(len(rows) - 1, lst["sel"] + step)) if rows else 0
        return i + 4
    if data.startswith(b"\x1b[", i):
        return i + 3
    byte = data[i:i + 1]
    if byte == b"\x1b":
        menu.break_list = None
    elif byte in (b"\r", b"\n"):
        if rows:
            engine.load_break(rows[min(lst["sel"], len(rows) - 1)])
            menu.break_list = None
        elif lst["sbuf"].strip():                  # nothing like it here: search for it
            engine.load_break(lst["sbuf"])
            menu.break_list = None
    elif byte in (b"\x7f", b"\x08"):
        lst["sbuf"] = lst["sbuf"][:-1]
        lst["sel"] = 0
    else:
        size = 1 if data[i] < 0xC0 else 2 if data[i] < 0xE0 else 3 if data[i] < 0xF0 else 4
        ch = data[i:i + size].decode("utf-8", "ignore")
        if ch.isprintable() and len(lst["sbuf"]) < MAX_TYPED:
            lst["sbuf"] += ch
            lst["sel"] = 0
        return i + size
    return i + 1


def list_view(engine, menu):
    """What the chooser panel shows."""
    loader, lst = engine.breaks, menu.break_list
    rows = []
    for name in filtered(engine, lst["sbuf"]):
        bpm = loader.bpm(name)
        rows.append((name, LIST_MARKS[loader.state(name)], f"{bpm:.0f}" if bpm else "", name == loader.name))
    cached, total = loader.progress()
    return {"rows": rows, "sel": lst["sel"], "sbuf": lst["sbuf"], "cached": cached, "total": total,
            "fetching": len(loader.fetching), "missing": loader.missing()}


class BreaksMixin:
    """The engine's BREAKS part (mixed into app.Engine): loading, slicing, sequence, pads, tunnel."""

    def apply_breaks(self):
        pc = lambda key: self.v(key) / 100
        fx = {k: pc(key) for k, key in zip(native.BREAK_FX, FX_KEYS)}
        self.mixer.breaks.update(
            on=float(self.tab_on("BREAKS")), level=pc("bvol") * 1.2, ratio=self.ratio("BREAKS"),
            slices=self.v("bslices"), repitch=int(self.v("bmode") == "REPITCH"), pitch=float(self.v("bpitch")),
            jump=pc("bjump"), **fx, filter=pc("bfilter"), gate=pc("bgate"), fill=pc("bfill"), kick=pc("bkick"),
            only=("ALL", "KICKS", "SNARES").index(self.v("bonly")),
            seq_mode=("OFF", "PLAY", "REC").index(self.v("bseq")), seq_len=self.v("bsteps"))
        self.sync_breaks()

    def break_loop(self):
        """(start frame, bpm, bars) of the loaded break, with ORIG and BARS overriding the guesses."""
        start, bpm, bars = self.breaks.info
        orig, length = self.v("borig"), self.v("bbars")
        return start, float(bpm if orig == "AUTO" else orig), bars if length == "AUTO" else length

    def sync_breaks(self):
        """Load a break when the tab is on and has none; hand the core a new loop or sequence when
        they changed; read back what REC recorded; roll TUNNEL each bar. Called on every change
        and every frame (loads finish in the background)."""
        if not self.native:
            return
        loader = self.breaks
        if self.tab_on("BREAKS") and loader.status == "EMPTY" and not loader.missing():
            loader.load(self.break_query or breaks_mod.DEFAULT)
        if self.break_seq != self._break_seq_sent:
            self._break_seq_sent = list(self.break_seq)
            self.mixer.break_seq(self.break_seq)
        elif self.v("bseq") == "REC":
            self.break_seq = self._break_seq_sent = self.mixer.break_seq()
        if loader.status != "READY":
            return
        self.break_query = loader.name
        loop = (loader.version, *self.break_loop(), self.v("bslices"), self.v("bcut"))
        if loop != self._break_loop:
            self._break_loop = loop
            _, start, bpm, bars, n, cut = loop
            pcm = breaks_mod.loop_bytes(loader.pcm, start, bpm, bars)
            self.mixer.break_load(pcm, breaks_mod.slice_table(pcm, n, cut, self.mixer.lib))
            self.mixer.breaks["beats"] = float(bars * BEATS_PER_BAR)
        self.tunnel()

    def tunnel(self, rng=random):
        """TUNNEL: on each new bar, by chance, hop to the cached break before or after this one."""
        if not (self.tab_on("BREAKS") and self.v("btunnel")):
            return
        bar = int(self.mixer.beats() * self.ratio("BREAKS") // BEATS_PER_BAR)
        if self._break_bar is not None and bar != self._break_bar and rng.random() < self.v("btunnel") / 100:
            self.breaks.step(rng.choice((-1, 1)))
        self._break_bar = bar

    def load_break(self, query=None, step=0):
        """A new break (catalog name, search words, a file path or a cached name), or step through
        the cached ones (step -1 / 1); switches the tab on."""
        if step:
            self.breaks.step(step)
        else:
            self.breaks.load(query)
        if self.v("on_breaks") != "ON":
            self.params["on_breaks"].index = 1
            self.apply()

    def pad(self, k, stutter=False):
        """Pad k (0-15) plays its slice now (spread over 32 / squeezed into 8 slices); in SEQ REC
        it's recorded too. Switches the tab on."""
        if not self.native:
            return
        if self.v("on_breaks") != "ON":
            self.params["on_breaks"].index = 1
            self.apply()
        self.mixer.break_pad(k * self.v("bslices") // 16, record=self.v("bseq") == "REC", stutter=stutter)

    def generate_seq(self, rng=random):
        """g: a new random sequence (in order, or a random slice by JUMP's chance, at least 30%), played."""
        n, chance = self.v("bslices"), max(0.3, self.v("bjump") / 100)
        steps = self.v("bsteps")
        seq = [rng.randrange(n) if rng.random() < chance else k % n for k in range(steps)]
        self.break_seq = seq + [-1] * (native.BREAK_SEQ_MAX - steps)
        if self.v("bseq") == "OFF":
            self.params["bseq"].index = 1
        self.apply()

    def clear_seq(self):
        self.break_seq = [-1] * native.BREAK_SEQ_MAX
        self.apply()


FX_KEYS = ("bstut", "brev", "bstop", "bcrush", "bdelay", "bcomb", "brepeat", "bscratch", "bsweep", "bfuzz",
           "bloss", "btight", "bpan")


def banner(engine):
    """(title, cells, tight) for BREAKS: the break, its tempo, and its slices (the playing one lit)."""
    if not engine.native:
        return "BREAKS 48K ONLY", [], True
    loader = engine.breaks
    if loader.status != "READY":
        why = loader.missing() or loader.status
        return (f"{why} {loader.name.upper()[:24]}" if loader.name else why), [], True
    _, bpm, bars = engine.break_loop()
    title = f"{loader.name.upper()[:20]} {bpm:.0f}BPM {bars}BAR"
    on = engine.tab_on("BREAKS")
    playing, fx = engine.mixer.break_slice() if on else (-1, 0)
    if engine.v("bseq") != "OFF":               # the sequence: its slices (base 36), the step playing lit
        steps = engine.v("bsteps")
        now = engine.mixer.break_step() % steps if on else -1
        return f"{title} {engine.v('bseq')}", [(SEQ_GLYPHS[s] if s >= 0 else "·", k == now, False)
                                               for k, s in enumerate(engine.break_seq[:steps])], True
    glyph = "_" if fx & 8192 else next((g for bit, g in BREAK_GLYPHS if fx & bit), "▸")
    return title, [(glyph if k == playing else "·", k == playing, False)
                   for k in range(engine.v("bslices"))], True
