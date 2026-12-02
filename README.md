# term-player

A single-file terminal music player (the installed command is `play`). Search
YouTube, Spotify, or SoundCloud and
stream the audio straight into your terminal — with a progress bar, an
arrow-key track list, an in-player settings menu, and background prefetch so the
next track starts instantly.

Its party trick is **high-quality audio on WSL2**. Running native Linux `mpv`
inside WSL routes through PulseAudio's RDP sink, which crackles and degrades.
`play` instead drives the **Windows** `mpv.exe` over a named-pipe IPC bridge, so
you get clean WASAPI output while still controlling everything from your Linux
terminal. On a real Linux box it falls back to native `mpv` over a Unix socket.

```
  ♪ Tycho - A Walk
  3:58  [2/10]
  ←→:seek ↑↓:vol Space:pause n/p:trk l:list s:settings q:quit

  01:24/3:58 [████████████░░░░░░░░░░░░░░░░] 35%
```

## Features

- **Three providers** — `youtube` (default, no setup), `soundcloud` (no setup),
  `spotify` (free API key; discovery via Spotify, audio streamed from YouTube).
- **Instant next track** — the upcoming song's stream URL is prefetched in the
  background while the current one plays. Search results are disk-cached.
- **Arrow-key track list** (`l`) with type-to-search, while audio keeps playing.
- **In-player settings menu** (`s`) — change provider, audio backend, window
  size, and position live; saved to your config.
- **tmux split UI** — opens in a small pane (configurable size/position) and
  leaves you a working shell next to it. Falls back to inline if tmux is absent.
- **Quality audio on WSL2** via the Windows `mpv.exe` WASAPI bridge.

## Dependencies

| Tool      | Needed for                                   | Install                         |
|-----------|----------------------------------------------|---------------------------------|
| `yt-dlp`  | search + stream resolution (all providers)   | `pip install yt-dlp`            |
| `mpv`     | playback — Windows `mpv.exe` on WSL, else Linux `mpv` | [mpv.io](https://mpv.io) / `apt install mpv` / `scoop install mpv` |
| `python3` | Spotify search + native-audio IPC bridge     | usually preinstalled            |
| `tmux`    | split-pane UI (optional — degrades to inline)| `apt install tmux`              |

`play` checks these on startup and tells you exactly what's missing.

## Install

```bash
git clone https://github.com/Padwaywaydonc/term-player.git
cd term-player
./install.sh        # symlinks ./play into ~/.local/bin
```

Make sure `~/.local/bin` is on your `PATH`. Or just copy `play` anywhere on your
`PATH` and `chmod +x` it.

## Usage

```bash
play                                    # no search words: opens tombola (below)
play lofi hip hop                       # search YouTube, start playing
play --provider soundcloud ambient      # use SoundCloud
play --provider spotify --pos left tycho
play --size 25 --pos bottom synthwave   # 25%-tall pane along the bottom
```

### Flags (persisted to `~/.config/play.conf` on each run)

| Flag                  | Values                          | Default            |
|-----------------------|---------------------------------|--------------------|
| `--provider`          | `youtube` `spotify` `soundcloud`| `youtube`          |
| `--audio`             | `wsl` `native`                  | auto (WSL→`wsl`)   |
| `--size`              | integer % of terminal           | `20`               |
| `--pos`               | `top` `bottom` `left` `right`   | `top`              |

### Controls

| Key       | Action            |
|-----------|-------------------|
| `←` / `→` | seek ∓10s         |
| `↑` / `↓` | volume ±5         |
| `Space`   | pause / resume    |
| `n` / `p` | next / previous   |
| `l`       | track list (arrows to navigate, type to search) |
| `s`       | settings menu     |
| `q`       | quit              |

## Tombola — generative synth

```bash
play                           # plain play opens tombola, in the same tmux split as the player
play --size 40                 # a taller pane for the full knob layout
play --audio native            # force PulseAudio/pacat instead of Windows mpv.exe
play --tombola                 # still works (same as plain play)
```

It uses `play`'s `--size` / `--pos` split (default: a small strip along the
top). In short panes it switches to a compact layout — planet and rings on the
left, the page tabs, the settings that fit (always including the selected one)
and key hints on the right; from 14 rows up you get the full layout with knobs.

A physics sequencer in the spirit of the OP-1 Tombola, drawn like a planet with
Saturn rings:

- **Balls** fall under gravity inside a spinning polygon. Every edge is a pad
  tuned to a step of the chosen scale; a ball that hits a pad hard enough plays
  it — small balls an octave up, large balls an octave down, harder hits louder.
  With `INSTR` set to `RESONATOR` each hit instead strikes a resonator: `MODEL`
  `MODAL` (tuned modes; `STRUCTURE` morphs string → bar → plate), `SYMPATH`
  (sympathetic strings), `STRING` (inharmonic / modulated string), `FM`,
  `SYMP-Q` (sympathetic strings on chord tunings) or `STR+REV` (string with its
  own reverb), with `BRIGHTNESS` (wood/nylon → glass/steel), `DAMPING`, `POSITION`
  (where the strike lands; the centre cancels even harmonics) and `POLY` (1, 2 or
  4 voices). Harder hits strike harder.
  `INSTR` `SYNTH` triggers a synth voice with 24 engines (`ENGINE`: virtual
  analog with or without filter, phase distortion, three 6-operator FM banks,
  wave terrain, string machine, chiptune, waveshaping, 2-op FM, grain/formant,
  additive, wavetable, chords, speech, swarm, noise, particles, string, modal,
  kick, snare, hi-hat) through its low-pass gate, with `HARMONICS`, `TIMBRE`,
  `MORPH`, `DECAY` and `COLOUR` (the gate: VCA-like → filter-like); 4 voices
  round-robin. `INSTR` `PHYSICAL` excites a modelled instrument — `EXCITER`
  `STRIKE`, `BOW`, `BLOW` or `ALL` — with `GEOMETRY` (string → bar → plate →
  bell), `BRIGHTNESS`, `DAMPING`, `POSITION` and `SPACE` (its own reverb).
- **Rings** are the chord. They circle the polygon as tilted ellipses (the
  near, lower half passes in front of it, the far half behind). Each ring sounds
  one chord note continuously — `RINGS` sets how many: root, + fifth, + third,
  + bass, with the outer ring the lowest. The moons are each note's volume
  envelope by height: a moon swells its note as it rises to the highest point of
  its ring and lets it fade toward the lowest — `TILT` moves those points, so it
  reshapes the swell (`FLOOR` is the volume left at the lowest point: 0% silent,
  100% a steady drone). Moons
  grow and glow as they get louder. The rings' `INSTR` is one of five built-in
  timbres or any of the 24 synth engines; with an engine (string machine,
  chords, additive, wavetable, 6-op FM, …) each ring is a synth voice whose
  low-pass gate the moon holds open, so a note grows darker as well as quieter
  as its moon sinks, and `HARMONICS`, `TIMBRE`, `MORPH` appear on the RINGS page. You choose the chord: `CHORD` holds a scale
  degree (`I`…`VII`, also keys `1`–`7` on the RINGS and CHORDS pages), runs a
  progression, or `RANDOM` — a random chord loop (see the CHORDS page below).
- **Grains** — a granular processor on its own `GRAINS` page. It records the
  balls, the rings or both (`SOURCE`; `ALL` includes the drums) and replays grains
  from it: `MODE` (`GRANULAR`, `STRETCH` time-stretching, `DELAY` looping delay,
  `SPECTRAL`, and `SCATTER`, a newer grain engine at 48 kHz where `SPREAD`
  randomises each grain's position, size and pitch),
  `DENSITY` (negative = steady rate, 0 = none, positive = random), `SIZE`,
  `POSITION` (how far back), `PITCH` (±12 semitones), `SPREAD` (stereo spread),
  `TEXTURE` (grain window: square → triangle → smooth, then a smearing diffuser),
  `FEEDBACK` (grains re-recorded; from about 75% in `GRANULAR`, `SPECTRAL` and
  `SCATTER` the cloud feeds itself and keeps going as an endless bed after the
  source stops; turn it down to let it fade), `WASH` (the grain engine's own
  reverb, as on the module: smears grains into a pad), `FREEZE` (stop
  recording and keep granulating what's in the buffer; also `f`) and `GRAIN`
  (level; the grains can sit as loud as the dry sound, softly limited so they
  never clip). Each grain shows as a brief spark.

- **Arpeggio** — `ARP` on the BALLS page (`UP` `DOWN` `UP-DN` `RANDOM`): every
  hit, with any instrument, plays the next note of the current chord (1-3-5-7
  over two octaves) instead of the wall's note.
- **Drums** — the `DRUMS` page. A drum-pattern map: `MAP X` goes from straight
  (four-on-the-floor kick, backbeat, offbeat hats) to broken, `MAP Y` from
  sparse to busy; `KICK` `SNARE` `HATS` set how many of each part's steps play,
  `CHAOS` adds random extra hits each bar. The tab starts off: `o` switches it on
  (`r` leaves it alone). `TONE`, `DECAY`, `VOL`. The kick follows
  the key. The top row shows the bar as sixteenths (`K` kick, `S` snare, `X`
  both, `H` hats; accents amber, the playing step lit).
- **FX** — the `FX` page: three effect slots, `A` `B` `C`, running side by
  side. Each has a `TYPE`, `IN` (what it hears), `MIX` and three knobs named
  after the type (`?` explains them):
  - `IN`: digits `1`-`6` toggle the balls, rings, grains, drums, breaks and
    radio on the slot under the cursor (`7` all / none), shown as `BRGDK♪`. Any
    mix works: one slot can take the balls and the break, another just the rings.
  - Space types add their sound to the dry mix: `REVERB` (`SIZE` `DAMP`
    `DIFFUSE`), `DELAY` (ping-pong on the master clock: `TIME` from 1/16 to a bar,
    with triplets and dotted values, `FEEDBACK`, `TONE`), `CHORUS` (`DEPTH`) and
    `SHIMMER` (pitch-shifted echoes into a reverb: `PITCH` −12 to +24, `SIZE`,
    `FEEDBACK` for an endless rising pad).
  - Reshape types replace what they take, so their `MIX` is dry/wet:
    `FILTER` (`CUTOFF` `RESO` `MODE` low-, band- or high-pass), `WARP` (the old
    WARP page: the balls cross-modulate the slot's sources, or its own sine on
    the chord root when it hears nothing else; `ALGO` sweeps crossfade, fold,
    ring modulation, XOR, compare and the vocoder; `TIMBRE`; `DRIVE`) and `CRUSH`
    (`BITS` `RATE` `DRIVE`).
  - The banner shows each slot's type, its main setting and its sources. A
    `TYPE` change fades the old effect out first. The master `REVERB` knob stays
    the global room. Settings from the old WARP page move to slot A.
- **Mods** — the `MODS` page: four slow modulation lanes from one function
  generator. `RATE`, `SHAPE`, `SLOPE` (rise vs fall), `SMOOTH`; `MODE` `PHASE`
  makes the lanes phase-shifted copies, `FREQ` runs them at related rates, `AMP`
  pans one shape across them, `SHIFT` sets how far apart they are. Aim each lane
  (`TO 1`…`TO 4`) at a sound setting — grain position/size/density/texture/level,
  the synth, resonator or physical voice, ring timbre, pad, reverb, FX slot knobs and mixes, drum
  map, chaos, or the rings' `TILT` — with a `DEPTH` of ±100%. The top row shows
  the four lanes live. With `SYNC` on (default) `CYCLE` sets one movement in bars
  of the clock, locked to the bar; off, `RATE` runs it freely.
- **Breaks** — the `BREAKS` tab is a breakbeat slicer in the spirit of
  [zeptocore](https://github.com/schollz/_core).
  - **Choosing a break:** `l`, `Enter` or `/` opens the chooser: 50 classic
    breaks (Amen, Think, Funky Drummer, Apache, Impeach the President, Levee…)
    plus anything else you've loaded, each marked `✓` cached, `↓` downloading,
    `✗` not found or `·` not yet, with its tempo. `↑↓` / PgUp PgDn move, typing
    filters, `Enter` loads; when nothing matches, `Enter` searches YouTube for
    what you typed (a local audio file path works too). `<` / `>` step through
    the cached ones. On start tombola downloads the whole list in the background
    (two at a time, a few minutes, ~100 MB in `~/.cache/play-tombola/breaks`);
    each break is fetched with `yt-dlp`, decoded by `ffmpeg`, trimmed and kept
    with its tempo, so later picks are instant and offline.
  - **Tempo:** guessed by the native core from the hits (and, for uploads that
    repeat the break, from the repeat length), folded into 70–160 BPM and shown
    in the top row. `ORIG` (BPM) and `BARS` override it.
  - **Slicing:** `SLICES` (8/16/32), `CUT` `EQUAL` or `HITS` (each cut moved onto
    the nearest drum hit). Kicks and snares are detected: `ONLY` plays just the
    kick or snare slices, `KICK` layers a synth kick under the kick slices.
  - **Playing:** slices follow the master clock. `SLICE` restarts each one on its
    step (the break follows `BPM` at its own pitch); `REPITCH` speeds it up or
    down like a record. `JUMP` is the chance of a random slice, `FILL` the chance
    that a 4-bar phrase ends in a fill, `TUNNEL` the chance each bar hops to the
    break before or after in the list. Every (re)start crossfades, so cuts don't click.
  - **Pads:** `p` turns the keyboard into 16 pads — `1234` `qwer` `asdf` `zxcv`
    play slices at once (shifted: stuttered); `p` or `Esc` leaves. A terminal
    can't see keys being held, so zeptocore's hold-two-keys gestures are the
    shifted keys here.
  - **Sequence:** `SEQ` `PLAY` plays the step sequence (`STEPS` long), `REC`
    records pad presses into it on the nearest step. `g` generates a random one,
    `Backspace` clears it. The banner shows it with the playing step lit. It's
    saved with your settings and in presets.
  - **Effects (`e`):** flips the knobs to the break's own effects — per-step
    chances of `STUTTER` `REVERSE` `TAPESTOP` `CRUSH` `DELAY` (ping-pong echo)
    `COMB` `REPEAT` (audio-rate loop) `SCRATCH` `SWEEP` (falling low-pass) `FUZZ`
    `LOSS` (worn tape) `TIGHT` (cut short) `PAN` (left-right swing). They only
    touch the break. `FILTER`, `GATE`, `PITCH` and `VOL` shape the rest.
  - The break joins the drum bus: FX slots and the grains
    (`SOURCE` `ALL`) hear it.
- **Radio** — the `RADIO` tab is `play`'s music player inside tombola's mix,
  with the same keys: `←` / `→` seek ∓10 s, `↑` / `↓` volume, `Space` pause,
  `n` / `p` next / previous, `l` the track list (arrows to navigate, type to
  search, Enter plays, Esc back; `/` or Enter open it too), `s` next source
  (`YOUTUBE` `SOUNDCLOUD` `SPOTIFY`; switching searches again). The page shows
  what's playing, a progress bar with the time, volume and source, and the
  results. It plays the ten results one after another. Spotify uses the API keys
  saved by `play`'s settings and plays each hit's YouTube match, as `play` does.
  Like `play`, it downloads each track with `yt-dlp` (to a temp folder removed on
  quit) and decodes it with `ffmpeg` — both must be installed; the last search is
  remembered.

**Every tab has an on/off switch: `o`.** Off tabs are struck through in the tab
row. BALLS off: the balls keep bouncing silently; RINGS off: no chord tones or
pad; CHORDS off: the chord stays put; GRAINS, DRUMS, FX, MODS, BREAKS, RADIO off: that
part goes quiet (with a short fade). So you can run just the radio, or just
rings and drums. `Space` still switches everything off at once; `u` (undo) never
changes the switches.

**Master clock.** `BPM` (10–200, on every timed page — it's one setting) is the
master; each timed tab (BALLS, RINGS, CHORDS, DRUMS, MODS) has `CLK`, a division
or multiple of it (`/8` `/4` `/3` `/2` `x1` `x2` `x3` `x4`), like clock dividers on
a modular rig: tabs can run at different speeds but always meet on the master's
downbeats. Following it: the drums' steps; ball hits with `QUANT` (`1/16` by
default: a hit waits for the next sixteenth; `OFF` plays at once); the rings with
`SYNC` on (default: the inner ring orbits once every `ORBIT` bars, the outer ones
at fixed multiples, so moons peak on the grid — the `MOON` chord clock follows);
the `BARS` chord clock (`CLOCK` `BARS`: change every `BARS` bars); and MODS with
`SYNC`. With the native core the clock is the audio sample counter, so it's exact.

**Audio engine.** `./install.sh` builds a small native core (`native/`, needs
`make` and `g++`): 48 kHz stereo, with the resonator, granular processor and
reverb, synth voice, physical-modelling voice and random-sequence DSP from
Emilie Gillet's open-source eurorack code (MIT — see `NOTICE`), plus the
ring-chord voices and the mix. `SYNTH` and `PHYSICAL` ball voices, the
synth-engine ring timbres, `SCATTER`, and the DRUMS, FX, MODS, BREAKS and RADIO pages need it
(the Python engine stands in with `BELL`, `MARIMBA` and `WARM`, and shows
DRUMS / MODS as `48K ONLY`). If it isn't built, tombola falls back to
its pure-Python engine (22.05 kHz mono, simplified resonator and grains); the
status line shows `48K` or `PY`, and `TOMBOLA_ENGINE=python` forces the fallback.
Ball instruments `PLUCK` (Karplus-Strong), `BELL` (FM), `MARIMBA`, `GLASS`,
`PAD`, `KALIMBA`, `VIBES`, `ORGAN`, `CHIME`, `SAW` are rendered in Python and
played by either engine, with an attack/release envelope. Audio goes to Windows
`mpv.exe` on WSL, or to `pacat` / Linux `mpv` natively. Graphics default to `PIXEL`:
half-block characters, two square pixels per cell with their own colour, which
every terminal and font draws as solid blocks. `v` also offers `BEHIND` (the
same scene, muted, filling the whole pane behind the text), `BLOCK` (octant
characters, finer but they need a font/terminal that has them) and `BRAILLE`.

**Live backdrop behind the whole terminal (Windows Terminal on WSL):** press `w`
(setting `WINDOW`). tombola opens a borderless window that follows your Windows
Terminal window and sits right behind it, drawing the scene smoothly at full
window resolution — every hit, flash and knob change, live. To see it through
the terminal, lower the profile's background opacity (Settings → your profile
→ Appearance → Background opacity, e.g. 60%, acrylic off). With `WINDOW` on, the
small strip drops its own picture and shows just the controls.

**CHORDS page — when and how the chord moves.** `CLOCK` `MOON` changes chord each
time the outer ring's moon passes its highest point (so the harmony moves with
the orbit you see); `TIME` every `CHANGE` seconds, varied by `JITTER`. `CHANCE`
is a coin toss on every tick: change, or stay. With `CHORD`
on `RANDOM` the chords come from a loop of `LENGTH` (1–16) steps: `DEJA VU` 0%
draws a new chord every step, up to 50% replays the loop with growing
probability (it slowly evolves), 50% locks it, above 50% shuffles it. `SPREAD`
sets how far a new chord may jump, `BIAS` favours colourful (II, III, VII) or
stable (I, IV, V, VI) chords. With the native core the loop runs on a deja-vu
random sequence and each value maps to a chord on a colourful → stable ladder:
`BIAS` sets where the chords centre, `SPREAD` how widely they vary (0 = one chord). The row at the top shows the loop, the playing
chord lit and freshly regenerated ones marked with a dot. `g` regenerates the
whole loop, `x` holds the current chord.

Settings are split over eight pages — `Tab` switches:

| Page    | Settings |
|---------|----------|
| `BALLS` | `KEY` `SCALE` `INSTR` `ARP` `ATTACK` `RELEASE` `SHAPE` `VISUAL` `BALLS` `GRAV` `ROT` `BOUNCE` `OCTAVE` `REVERB` `GRAIN` `VOL` (ball volume); with `INSTR` `RESONATOR`: `MODEL` `STRUCTURE` `BRIGHTNESS` `DAMPING` `POSITION` `POLY` in place of `ATTACK` `RELEASE` |
| `CHORDS` | `KEY` `SCALE` `CHORD` `CLOCK` (`MOON` `TIME`) `VISUAL` `WINDOW` `CHANGE` `JITTER` `CHANCE` `LENGTH` `DEJA VU` `SPREAD` `BIAS` `OCTAVE` |
| `GRAINS` | `KEY` `SCALE` `SOURCE` (`ALL` `BALLS` `RINGS`) `MODE` `FREEZE` `VISUAL` `WINDOW` `GRAIN` (level) `DENSITY` `SIZE` `POSITION` `PITCH` `SPREAD` `TEXTURE` `FEEDBACK` `WASH` `REVERB` |
| `DRUMS` | `KEY` `SCALE` `VISUAL` `WINDOW` `MAP X` `MAP Y` `CHAOS` `KICK` `SNARE` `HATS` `TONE` `DECAY` `VOL` `BPM` `CLK` |
| `FX` | `KEY` `SCALE` `A TYPE` `B TYPE` `C TYPE` (`OFF` `REVERB` `DELAY` `CHORUS` `SHIMMER` `FILTER` `WARP` `CRUSH`) `VISUAL` `WINDOW`; per slot `IN` `MIX` and three knobs named by its type |
| `MODS` | `KEY` `SCALE` `MODE` (`PHASE` `FREQ` `AMP`) `SYNC` `VISUAL` `WINDOW` `CYCLE` (or `RATE` with `SYNC` off) `SHAPE` `SLOPE` `SMOOTH` `SHIFT` `TO 1`…`TO 4` with a `DEPTH` each, `BPM` `CLK` |
| `BREAKS` | `VIEW` (`SLICER` `FX`) `MODE` (`SLICE` `REPITCH`) `SLICES` `CUT` (`EQUAL` `HITS`) `BARS` `ORIG` `ONLY` (`ALL` `KICKS` `SNARES`) `SEQ` (`OFF` `PLAY` `REC`) `VISUAL` `WINDOW` `JUMP` `FILL` `TUNNEL` `STEPS` `KICK` `FILTER` `GATE` `PITCH` `VOL` `BPM` `CLK`; with `VIEW` `FX`: `STUTTER` `REVERSE` `TAPESTOP` `CRUSH` `DELAY` `COMB` `REPEAT` `SCRATCH` `SWEEP` `FUZZ` `LOSS` `TIGHT` `PAN` `VOL` |
| `RADIO` | `SOURCE` (`YOUTUBE` `SOUNDCLOUD` `SPOTIFY`) `VISUAL` `WINDOW` `VOL` |

BALLS also has `QUANT`, `BPM` and `CLK`; RINGS `SYNC`, `ORBIT` (in place of
`SPEED` while synced), `BPM` and `CLK`; CHORDS `CLOCK` `BARS`, `BPM` and `CLK`.
| `RINGS` | `KEY` `SCALE` `INSTR` (ring timbre: `WARM` `GLASS` `SINE` `ORGAN` `SAW`) `CHORD` (held degree `I`…`VII`, or a progression) `RATIO` (orbit speeds: `KEPLER` outer-slower, `HARM`, `PRIME`, `GOLD`, `SYNC`) `VISUAL` `WINDOW` `RINGS` (chord notes, 0–4) `MOONS` (swells per orbit) `SPEED` `TILT` `OCTAVE` (−3…+3; 0 = lowest clearly audible, below = sub-bass) `PAD` (ring level) `FLOOR` (volume with the moon at its lowest: 0% silent … 100% drone) `REVERB` `GRAIN` `VOL` (ring volume) |

In a full-size pane every setting of the page is a knob along the bottom.

| Key            | Action                                    |
|----------------|-------------------------------------------|
| `Tab`          | switch page: BALLS / RINGS / CHORDS / GRAINS / DRUMS / FX / MODS / BREAKS / RADIO |
| BREAKS page    | `l` / `Enter` / `/` chooser, `<` `>` previous / next break, `p` pads, `g` random sequence, `Backspace` clear it, `e` slicer / FX knobs |
| `o`            | this tab on / off                         |
| RADIO page     | play's keys: `←→` seek, `↑↓` volume, `Space` pause, `n`/`p` next/prev, `l` list (type to search), `s` source |
| `←` / `→`      | select setting (also `h` / `l`)           |
| `↑` / `↓`      | change it (also `k` / `j`)                |
| `3` … `8`      | BALLS page: shape — triangle, square, pentagon … octagon |
| `1` … `7`      | RINGS / CHORDS page: hold chord I … VII   |
| `1` … `4`      | MODS page: jump to mover 1 … 4 (its `TO` setting) |
| `1` … `7`      | FX page: toggle what the slot under the cursor hears: balls / rings / grains / drums / breaks / radio, `7` all or none |
| `?`            | help: a plain-words line about the selected setting (follows the cursor; `?` again hides it) |
| `g`            | regenerate the RANDOM chord loop          |
| `x`            | hold the current chord (no changes)       |
| `s` / `S`      | next / previous shape                     |
| `n` / `N`      | next / previous key                       |
| `c` / `C`      | next / previous scale                     |
| `i` / `I`      | next / previous instrument (balls, or ring timbre on the RINGS page) |
| `v`            | visual: pixel / behind / blocks / braille |
| `w`            | live backdrop window behind Windows Terminal |
| `f`            | freeze the grain buffer                   |
| `Space`        | on / off (freezes everything, mutes the pad) |
| `r`            | random: rolls only the page shown (BALLS also drops fresh balls); never VOL or shared settings (KEY, SCALE, CHORD, ring OCTAVE, REVERB, GRAIN, VISUAL, WINDOW), DRUMS `PLAY`, or FX `IN` and `MIX` |
| `u`            | undo the last `r` or preset load (remembers the last 20, across restarts) |
| `P` then `1`-`9` | save a preset to that slot              |
| `L` then `1`-`9` | load a preset (any other key cancels)   |
| `q`            | quit                                      |

Settings are saved to `~/.config/play-tombola.json` after every change and come
back the next time you open it, so a sound you like is still there — even if
the pane was closed without `q`. The RANDOM chord loop is drawn from a seed
that is saved too, so the same loop comes back after a restart (`g` draws a new
loop with a new seed).

**Presets.** `P` then a digit saves everything (every setting except WINDOW,
the chord loop's seed and the radio search) to slot 1-9 in
`~/.config/play-tombola-presets/slot-N.json`; `L` then a digit loads it, with
the same RANDOM chord loop and the same CHANCE / JITTER / ARP RANDOM coin
tosses. `u` undoes a load. Ball positions are not part of a preset: the
physics runs in real time.

The code lives in
`tombola/` (physics, rings, synth, audio output, UI, params). Tests:
`python3 test/test_tombola.py` and `test/e2e-tombola.sh`.

## Configuration

Settings live in `~/.config/play.conf` and are rewritten whenever you launch or
change something in the settings menu:

```ini
PLAY_SIZE=20
PLAY_POS=top
PLAY_AUDIO=wsl
PLAY_PROVIDER=youtube
```

### Spotify (optional)

Spotify has no unauthenticated search API, so you need a free key (no Premium,
no username/password):

1. Go to <https://developer.spotify.com/dashboard> and create an app.
2. Copy the **Client ID** and **Client Secret**.
3. Add them in the in-player settings menu (press `s` → switch provider to
   `spotify` → fill the fields), or put them in `~/.config/play.conf`:

   ```ini
   SPOTIFY_CLIENT_ID=your_id
   SPOTIFY_CLIENT_SECRET=your_secret
   ```

Spotify is used for *discovery* (it has the best metadata); the actual audio is
resolved from YouTube.

### Path overrides

Auto-detection covers the common cases. To force a binary or temp dir:

```bash
export PLAY_MPV_LINUX=/usr/bin/mpv
export PLAY_MPV_WIN="/mnt/c/Program Files/mpv/mpv.exe"
export PLAY_WIN_TEMP='C:\Users\you\AppData\Local\Temp'
```

## How the WSL audio bridge works

1. `yt-dlp` resolves a direct stream URL.
2. The URL is written to an `.m3u` in the Windows `%TEMP%` dir (so the Windows
   process can read it).
3. `mpv.exe` plays it with `--input-ipc-server=\\.\pipe\<name>` (a Windows named
   pipe).
4. A small PowerShell bridge pipes your keypress commands from a Linux FIFO into
   that named pipe, so seeking/volume/pause work across the WSL↔Windows boundary.

On native Linux the same control flow uses an `mpv` Unix socket and a tiny
Python bridge instead.

## Legal

For personal use. `play` builds on `yt-dlp`; respect the terms of service of
whichever provider you query, and don't redistribute copyrighted audio. No
credentials are bundled — your Spotify key (if any) stays in your local config.

## License

MIT — see [LICENSE](LICENSE).
