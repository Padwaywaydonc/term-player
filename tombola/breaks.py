"""BREAKS: find a drum break, cut its loop and hand it to the native core's slicer.

A catalog break (see catalog.py), a search or a local audio file path is
fetched with yt-dlp and decoded by ffmpeg to 48 kHz stereo, at most MAX_S
seconds of it. What's kept in the cache folder is the trimmed sound (at most
KEEP_S seconds) and its guessed tempo, so it loads instantly and offline next
time. prefetch() fills the cache with the whole catalog in the background. The loop starts at the
first loud hit. Its tempo comes from the loop's length when the file is a
short pre-cut loop (1, 2, 4 or 8 bars, whichever lands nearest a usual break
tempo), else from the hits' rhythm (onset autocorrelation). ORIG BPM and BARS
override either guess. The core plays it (see native/breaks.h); native only.
"""
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
from array import array

import native
from catalog import CATALOG, query_for

CACHE = os.path.expanduser("~/.cache/play-tombola/breaks")
RATE = 48000
FRAME = 4                         # bytes per stereo s16 frame
MAX_S = 30                        # seconds of a file kept
LOOP_S = 16                       # a file this short is taken as a pre-cut loop
KEEP_S = 12                       # seconds of a break kept in the cache
WORKERS = 2                       # downloads at once while prefetching
FETCH_TIMEOUT = 180
BPM_LO, BPM_HI, BPM_MID = 70.0, 160.0, 120.0     # where break tempos are folded into
META_VERSION = 2                  # cached tempos older than this are worked out again
HOP = 480                         # 10 ms onset-envelope hop
ONSET = 0.1                       # the loop starts where the level first reaches this share of the peak
TAIL = 0.01                       # ... and ends where it last reaches this one (silent tails dropped)
AGREE = 0.04                      # a length guess further than this from the hits' tempo loses to it
DEFAULT = CATALOG[0]


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "break"


def left_channel(pcm):
    samples = array("h")
    samples.frombytes(pcm[:len(pcm) // FRAME * FRAME])
    return samples[::2]


def first_hit(mono):
    """Frame of the first sample at ONSET x the peak (skips silence and count-ins' hiss)."""
    if not mono:
        return 0
    peak = max(max(mono), -min(mono))
    limit = peak * ONSET
    return next((i for i, x in enumerate(mono) if abs(x) >= limit), 0)


def last_sound(mono):
    """Frame after the last sample at TAIL x the peak (drops a silent tail)."""
    if not mono:
        return 0
    limit = max(max(mono), -min(mono)) * TAIL
    return len(mono) - next((i for i, x in enumerate(reversed(mono)) if abs(x) >= limit), 0)


def fold(bpm):
    while bpm < BPM_LO:
        bpm *= 2
    while bpm > BPM_HI:
        bpm /= 2
    return bpm


def loop_guess(seconds):
    """(bpm, bars) when seconds is a whole loop of 1/2/4/8 bars, nearest BPM_MID; None if none fits."""
    fits = [(abs(bpm - BPM_MID), bpm, bars) for bars in (1, 2, 4, 8)
            for bpm in [bars * 4 * 60 / seconds] if BPM_LO <= bpm <= BPM_HI]
    return min(fits)[1:] if fits else None


def onset_bpm(mono):
    """Tempo from the onset envelope's autocorrelation (lags of 60..200 BPM)."""
    energy = [sum(abs(x) for x in mono[i:i + HOP:8]) for i in range(0, len(mono) - HOP, HOP)]
    flux = [max(0.0, b - a) for a, b in zip(energy, energy[1:])]
    if len(flux) < 200:
        return BPM_MID
    lo, hi = int(6000 / 200), int(6000 / 60)
    best = max(range(lo, hi + 1), key=lambda lag: sum(a * b for a, b in zip(flux, flux[lag:])) / (len(flux) - lag))
    return fold(6000 / best)


def bars_for(loop_s, tempo):
    """The bar count (1/2/4/8) that makes a loop of loop_s seconds closest to tempo, among
    those giving a usual break tempo (BPM_LO..BPM_HI); None when none does (a half-bar loop)."""
    counts = [b for b in (1, 2, 4, 8) if BPM_LO <= b * 240 / loop_s < BPM_HI]
    return min(counts, key=lambda b: abs(math.log(b * 240 / loop_s / fold(tempo)))) if counts else None


def analyse(pcm, lib=None):
    """(start frame, bpm, bars) for decoded 48 kHz stereo s16. With the native core (lib),
    its onset analysis; a clearly repeating upload's repeat period then fixes the tempo."""
    mono = left_channel(pcm)
    start, end = first_hit(mono), last_sound(mono)
    seconds = max(0, end - start) / RATE
    if lib is not None:
        tempo, loop_s = native.break_tempo(lib, pcm[start * FRAME:end * FRAME])
        tempo = fold(tempo)
        bars = bars_for(loop_s, tempo) if loop_s > 0 else None
        if bars:
            return start, bars * 240 / loop_s, bars
    else:
        tempo = onset_bpm(mono[start:end])
    if seconds <= LOOP_S:
        guess = loop_guess(seconds)
        if guess and abs(guess[0] - tempo) <= AGREE * tempo:
            return start, guess[0], guess[1]
    bars = min((1, 2, 4, 8), key=lambda b: abs(b * 240 / tempo - seconds)) if seconds <= LOOP_S else 2
    return start, tempo, bars


def loop_bytes(pcm, start, bpm, bars):
    """The loop region: bars bars at bpm from start (shorter if the file ends first)."""
    frames = int(bars * 4 * 60 / bpm * RATE)
    return pcm[start * FRAME:(start + frames) * FRAME]


def slice_table(pcm, n, cut="EQUAL", lib=None):
    """[(start frame, kind)] for n slices of a loop: even cuts, or (HITS) each cut moved onto the
    nearest drum hit within half a slice. kind: 1 kick, 2 snare, from the hits near its start
    (the native core finds them; without it every kind is 0)."""
    frames = len(pcm) // FRAME
    size = frames / n
    hits = native.break_hits(lib, pcm) if lib is not None else []
    starts = []
    for k in range(n):
        at = int(k * size)
        if cut == "HITS" and hits:
            near = min(hits, key=lambda h: abs(h[0] - at))[0]
            if abs(near - at) <= size / 2:
                at = near
        if starts and at <= starts[-1]:          # two cuts on one hit: keep the even one
            at = max(int(k * size), starts[-1] + 1)
        starts.append(at)
    table = []
    for k, at in enumerate(starts):
        end = starts[k + 1] if k + 1 < n else frames
        kind = 0
        for pos, bits in hits:
            if at - 480 <= pos < at + (end - at) / 2:
                kind |= bits
        table.append((at, kind))
    return table


class BreakLoader:
    """Fetches, decodes and caches breaks off the main thread; the engine reads .pcm and .info."""

    def __init__(self, popen=subprocess.Popen, which=shutil.which, cache=CACHE, catalog=CATALOG, lib=None):
        self.popen, self.which, self.cache, self.catalog = popen, which, cache, tuple(catalog)
        self.lib = lib                   # the native core: its onset analysis (else a rougher Python one)
        self.status = "EMPTY"            # EMPTY, LOADING, READY, or a short error
        self.name = ""
        self.pcm = b""
        self.info = None                 # (start frame, bpm, bars) for .pcm
        self.version = 0                 # bumped on every new break: the engine reloads the core
        self.fetching, self.failed = set(), set()      # catalog / searched names, by state
        self.prefetching = False
        self._gen = 0
        self._procs = []
        self._lock = threading.Lock()
        self._closed = False

    def missing(self):
        tools = [t for t in ("yt-dlp", "ffmpeg") if not self.which(t)]
        return f"NEEDS {' + '.join(tools).upper()}" if tools else ""

    # --- what the UI asks ---------------------------------------------------------
    def is_cached(self, name):
        return os.path.isfile(self._raw(name))

    def cached(self):
        """Names of the breaks in the cache, oldest first."""
        try:
            files = [f for f in os.listdir(self.cache) if f.endswith(".s16")]
        except OSError:
            return []
        files.sort(key=lambda f: os.path.getmtime(os.path.join(self.cache, f)))
        return [self._meta(f[:-4]).get("name", f[:-4]) for f in files]

    def entries(self):
        """Every break the chooser lists: the catalog, then the others in the cache."""
        names = list(self.catalog)
        return names + [n for n in self.cached() if n not in names]

    def state(self, name):
        """CACHED, FETCHING, FAILED or '' (not fetched yet)."""
        if self.is_cached(name):
            return "CACHED"
        return "FETCHING" if name in self.fetching else "FAILED" if name in self.failed else ""

    def bpm(self, name):
        bpm = self._meta(slug(name)).get("bpm")
        return bpm if isinstance(bpm, (int, float)) else None

    def progress(self):
        """(cached, total) of the catalog."""
        return sum(self.is_cached(n) for n in self.catalog), len(self.catalog)

    # --- actions --------------------------------------------------------------------
    def load(self, name):
        """Load a break by catalog name, search words, a local file path or a cached name."""
        name = name.strip()
        if not name:
            return
        self._gen += 1
        self.status, self.name = "LOADING", name
        threading.Thread(target=self._load, args=(self._gen, name), daemon=True).start()

    def step(self, d):
        """The previous / next cached break, in the chooser's order."""
        names = [n for n in self.entries() if self.is_cached(n)]
        if names:
            at = names.index(self.name) if self.name in names else -1
            self.load(names[(at + d) % len(names)])

    def prefetch(self):
        """Fetch every catalog break not cached yet, WORKERS at a time (once per run); cached ones
        with an older tempo guess get a new one."""
        if self.prefetching or self.missing():
            return
        self.prefetching = True
        todo = [n for n in self.entries() if not self.is_cached(n) or self._meta(slug(n)).get("v") != META_VERSION]
        lock = threading.Lock()

        def worker():
            while not self._closed:
                with lock:
                    if not todo:
                        return
                    name = todo.pop(0)
                if self.is_cached(name):
                    self._refresh(name)
                elif name not in self.fetching and name in self.catalog:
                    self._fetch_and_store(name)
        for _ in range(WORKERS):
            threading.Thread(target=worker, daemon=True).start()

    def close(self):
        """Stop every download (called on quit)."""
        with self._lock:
            self._closed = True
            for proc in self._procs:
                if proc.poll() is None:
                    proc.kill()
            self._procs = []

    # --- workers ----------------------------------------------------------------------
    def _raw(self, name):
        return os.path.join(self.cache, slug(name) + ".s16")

    def _meta(self, key):
        try:
            with open(os.path.join(self.cache, key + ".json")) as f:
                meta = json.load(f)
            return meta if isinstance(meta, dict) else {}
        except (OSError, ValueError):
            return {}

    def _refresh(self, name):
        """Trim a cached break and guess its tempo again (it's from an older version)."""
        try:
            with open(self._raw(name), "rb") as f:
                self._store(name, f.read())
        except OSError:
            pass

    def _store(self, name, pcm):
        """Trim decoded audio to its sound (from the first hit, at most KEEP_S s), guess its tempo,
        cache both: (pcm, (0, bpm, bars))."""
        start, bpm, bars = analyse(pcm, self.lib)
        end = min(last_sound(left_channel(pcm)), start + KEEP_S * RATE)
        pcm = pcm[start * FRAME:end * FRAME]
        os.makedirs(self.cache, exist_ok=True)
        tmp = self._raw(name) + ".tmp"
        with open(tmp, "wb") as f:
            f.write(pcm)
        os.replace(tmp, self._raw(name))
        self._write_meta(name, bpm, bars)
        return pcm, (0, bpm, bars)

    def _write_meta(self, name, bpm, bars):
        with open(os.path.join(self.cache, slug(name) + ".json"), "w") as f:
            json.dump({"name": name, "bpm": round(bpm, 2), "bars": bars, "v": META_VERSION}, f)

    def _load(self, gen, name):
        try:
            if self.is_cached(name):
                with open(self._raw(name), "rb") as f:
                    pcm = f.read()
                meta = self._meta(slug(name))
                bpm, bars = meta.get("bpm"), meta.get("bars")
                if meta.get("v") == META_VERSION and isinstance(bpm, (int, float)) and bars in (1, 2, 4, 8):
                    info = (0, float(bpm), int(bars))
                else:                                # from an older version: trim and guess again
                    pcm, info = self._store(name, pcm)
            else:
                stored = self._fetch_and_store(name)
                if stored is None:
                    return self._fail(gen, "NOTHING FOUND")
                pcm, info = stored
        except OSError:
            return self._fail(gen, "LOAD FAILED")
        if gen == self._gen and pcm:
            self.pcm, self.info = pcm, info
            self.status = "READY"
            self.version += 1

    def _fail(self, gen, status):
        if gen == self._gen:
            self.status = status

    def _fetch_and_store(self, name):
        """Fetch, trim and cache a break: (pcm, info), or None (and marked FAILED)."""
        self.fetching.add(name)
        try:
            pcm = self._fetch(query_for(name))
            if not pcm:
                self.failed.add(name)
                return None
            stored = self._store(name, pcm)
            self.failed.discard(name)
            return stored
        except OSError:
            self.failed.add(name)
            return None
        finally:
            self.fetching.discard(name)

    def _run(self, args, capture=False):
        """Run a tool (killable by close()); its stdout when capture, else its exit code."""
        with self._lock:
            if self._closed:
                return None
            proc = self.popen(args, stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
            self._procs.append(proc)
        try:
            out, _ = proc.communicate(timeout=FETCH_TIMEOUT)
            return out if capture else proc.returncode
        except subprocess.TimeoutExpired:
            proc.kill()
            return None
        finally:
            with self._lock:
                if proc in self._procs:
                    self._procs.remove(proc)

    def _fetch(self, query):
        """Decoded audio for a local file or the first short search hit; None when nothing came back."""
        if self.missing():
            return None
        path = os.path.expanduser(query)
        if os.path.isfile(path):
            return self._decode(path)
        work = tempfile.mkdtemp(prefix="tombola-break-")
        try:
            self._run(["yt-dlp", "-f", "bestaudio", "--no-playlist", "--match-filters", "duration<150",
                       "--max-downloads", "1", "-o", os.path.join(work, "break.%(ext)s"), f"ytsearch5:{query}"])
            files = [os.path.join(work, f) for f in os.listdir(work) if not f.endswith(".part")]
            return self._decode(files[0]) if files else None
        except OSError:
            return None
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _decode(self, path):
        return self._run(["ffmpeg", "-loglevel", "quiet", "-t", str(MAX_S), "-i", path,
                          "-f", "s16le", "-ac", "2", "-ar", str(RATE), "-"], capture=True) or None
