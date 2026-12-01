"""BREAKS: find a drum break, cut its loop and hand it to the native core's slicer.

A search (or a local audio file path) is fetched with yt-dlp and decoded by
ffmpeg to 48 kHz stereo, at most MAX_S seconds of it, and kept in a cache
folder so it loads instantly (and offline) next time. The loop starts at the
first loud hit. Its tempo comes from the loop's length when the file is a
short pre-cut loop (1, 2, 4 or 8 bars, whichever lands nearest a usual break
tempo), else from the hits' rhythm (onset autocorrelation). ORIG BPM and BARS
override either guess. The core plays it (see native/breaks.h); native only.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from array import array

CACHE = os.path.expanduser("~/.cache/play-tombola/breaks")
RATE = 48000
FRAME = 4                         # bytes per stereo s16 frame
MAX_S = 30                        # seconds of a file kept
LOOP_S = 16                       # a file this short is taken as a pre-cut loop
BPM_LO, BPM_HI, BPM_MID = 70.0, 190.0, 130.0
HOP = 480                         # 10 ms onset-envelope hop
ONSET = 0.1                       # the loop starts where the level first reaches this share of the peak
TAIL = 0.01                       # ... and ends where it last reaches this one (silent tails dropped)
AGREE = 0.04                      # a length guess further than this from the hits' tempo loses to it
DEFAULT = "amen break"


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


def analyse(pcm):
    """(start frame, bpm, bars) for decoded 48 kHz stereo s16."""
    mono = left_channel(pcm)
    start, end = first_hit(mono), last_sound(mono)
    seconds = max(0, end - start) / RATE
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


class BreakLoader:
    """Fetches and decodes breaks off the main thread; the engine reads .pcm and .info."""

    def __init__(self, run=subprocess.run, which=shutil.which, cache=CACHE):
        self.run, self.which, self.cache = run, which, cache
        self.status = "EMPTY"            # EMPTY, LOADING, READY, or a short error
        self.name = ""
        self.pcm = b""
        self.info = None                 # (start frame, bpm, bars) guessed for .pcm
        self.version = 0                 # bumped on every new break: the engine reloads the core
        self._gen = 0

    def missing(self):
        tools = [t for t in ("yt-dlp", "ffmpeg") if not self.which(t)]
        return f"NEEDS {' + '.join(tools).upper()}" if tools else ""

    def cached(self):
        """Names of the breaks in the cache, oldest first."""
        try:
            files = [f for f in os.listdir(self.cache) if f.endswith(".s16")]
        except OSError:
            return []
        files.sort(key=lambda f: os.path.getmtime(os.path.join(self.cache, f)))
        return [self._meta(f[:-4]).get("name", f[:-4]) for f in files]

    def load(self, query):
        """Load a break by search words, a local file path, or a cached name (in the background)."""
        query = query.strip()
        if not query:
            return
        self._gen += 1
        self.status, self.name = "LOADING", query
        threading.Thread(target=self._load, args=(self._gen, query), daemon=True).start()

    def step(self, d):
        """The previous / next cached break."""
        names = self.cached()
        if names:
            at = names.index(self.name) if self.name in names else -1
            self.load(names[(at + d) % len(names)])

    # --- workers ----------------------------------------------------------------
    def _meta(self, key):
        try:
            with open(os.path.join(self.cache, key + ".json")) as f:
                meta = json.load(f)
            return meta if isinstance(meta, dict) else {}
        except (OSError, ValueError):
            return {}

    def _load(self, gen, query):
        key = slug(query)
        raw = os.path.join(self.cache, key + ".s16")
        try:
            if os.path.isfile(raw):
                with open(raw, "rb") as f:
                    pcm = f.read()
            else:
                pcm = self._fetch(query)
                if pcm is None:
                    return self._fail(gen, "NOTHING FOUND")
                os.makedirs(self.cache, exist_ok=True)
                with open(raw, "wb") as f:
                    f.write(pcm)
                with open(os.path.join(self.cache, key + ".json"), "w") as f:
                    json.dump({"name": query}, f)
            info = analyse(pcm)
        except OSError:
            return self._fail(gen, "LOAD FAILED")
        if gen == self._gen and pcm:
            self.pcm, self.info = pcm, info
            self.status = "READY"
            self.version += 1

    def _fail(self, gen, status):
        if gen == self._gen:
            self.status = status

    def _fetch(self, query):
        """Decoded audio for a local file or the first search hit; None when nothing came back."""
        if self.missing():
            return None
        path = os.path.expanduser(query)
        if os.path.isfile(path):
            return self._decode(path)
        work = tempfile.mkdtemp(prefix="tombola-break-")
        try:
            done = self.run(["yt-dlp", "-f", "bestaudio", "--no-playlist", "--match-filters", "duration<600",
                             "--max-downloads", "1", "-o", os.path.join(work, "break.%(ext)s"),
                             f"ytsearch3:{query}"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
            files = [os.path.join(work, f) for f in os.listdir(work)] if done is not None else []
            return self._decode(files[0]) if files else None
        except (OSError, subprocess.SubprocessError):
            return None
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _decode(self, path):
        done = self.run(["ffmpeg", "-loglevel", "quiet", "-t", str(MAX_S), "-i", path,
                         "-f", "s16le", "-ac", "2", "-ar", str(RATE), "-"],
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
        return done.stdout or None
