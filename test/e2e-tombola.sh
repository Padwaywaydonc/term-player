#!/usr/bin/env bash
# E2E test for plain `play` (tombola): the generative synth must start without the
# music stack (no yt-dlp on PATH), draw the polygon + parameter panel, stream
# non-silent PCM into the audio sink, react to keys, and on quit restore the
# terminal, close the sink, and persist its settings.
#
# Strategy: point PLAY_MPV_WIN at a fake "mpv.exe" that records its argv and
# stdin, run `play --tombola --audio wsl` in a detached tmux pane, then inspect
# the pane, the recorded PCM, and the saved config.
#
# Usage: PLAY_BIN=/path/to/play ./e2e-tombola.sh
set -uo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
PLAY_BIN="${PLAY_BIN:-$HERE/play}"
[ -x "$PLAY_BIN" ] || { echo "FAIL: play binary not found/executable: $PLAY_BIN" >&2; exit 2; }
command -v tmux >/dev/null || { echo "FAIL: tmux required for this test" >&2; exit 2; }

WORK=$(mktemp -d)
SESS="playtombolatest_$$"

cleanup() {
    tmux kill-session -t "$SESS" 2>/dev/null
    rm -rf "$WORK"
}
trap cleanup EXIT

mkdir -p "$WORK/bin" "$WORK/home/.config"

# ── Fake mpv.exe: record argv + PCM from stdin ───────────────────────────────
cat > "$WORK/bin/mpv.exe" <<EOF
#!/usr/bin/env bash
printf '%s\n' "\$@" > "$WORK/sink.args"
cat > "$WORK/sink.pcm"
echo closed > "$WORK/sink.done"
EOF
chmod +x "$WORK/bin/mpv.exe"

# PATH without yt-dlp proves tombola doesn't depend on the music stack.
ln -s "$(command -v python3)" "$WORK/bin/python3"
for t in bash cat dirname readlink grep stty sleep env; do
    p=$(command -v "$t") && ln -sf "$p" "$WORK/bin/$t"
done

tmux new-session -d -s "$SESS" -x 110 -y 34 \
    "env -i HOME=$WORK/home TERM=xterm-256color PATH=$WORK/bin PLAY_MPV_WIN=$WORK/bin/mpv.exe \
     bash -c '$PLAY_BIN --audio wsl; echo EXIT=\$? > $WORK/exit; stty -a > $WORK/stty; sleep 30'"

FAIL=0
fail() { echo "FAIL: $*"; FAIL=1; }

sleep 3
SCREEN=$(tmux capture-pane -p -t "$SESS")
for label in TOMBOLA HITS RINGS KEY SCALE INSTR ATTACK RELEASE SHAPE VISUAL BALLS GRAV ROT BOUNCE OCTAVE REVERB GRAIN VOL; do
    grep -q "$label" <<<"$SCREEN" || fail "screen is missing label $label"
done
grep -q '[▀▄█]' <<<"$SCREEN" || fail "no pixel canvas on screen"

# Select GRAV (right of BALLS) and raise it twice: 30 -> 40; hotkeys: triangle, next scale.
tmux send-keys -t "$SESS" Right Up Up 3 c
sleep 0.5
SCREEN2=$(tmux capture-pane -p -t "$SESS")
grep -q 'TRI' <<<"$SCREEN2" || fail "hotkey 3 did not switch shape to TRI"
grep -q 'MAJOR' <<<"$SCREEN2" || fail "hotkey c did not advance scale MINOR -> MAJOR"

# Tab to the RINGS page, raise RINGS 3 -> 4.
tmux send-keys -t "$SESS" Tab Up
sleep 0.5
SCREEN3=$(tmux capture-pane -p -t "$SESS")
for label in MOONS ORBIT TILT PAD FLOOR CHORD RATIO INSTR SYNC BPM CLK; do
    grep -q "$label" <<<"$SCREEN3" || fail "RINGS page is missing label $label"
done

# Tab on to CHORDS: the Marbles-style loop controls and the chord row.
tmux send-keys -t "$SESS" Tab
sleep 0.5
SCREEN4=$(tmux capture-pane -p -t "$SESS")
for label in CLOCK CHANGE JITTER CHANCE LENGTH "DEJA VU" SPREAD BIAS CHORD; do
    grep -q "$label" <<<"$SCREEN4" || fail "CHORDS page is missing label $label"
done

# Tab past GRAINS to the three newer pages: DRUMS (pattern bar), WARP, MODS.
check_page() {   # $1 page name, rest: labels it must show
    local page=$1 screen; shift
    tmux send-keys -t "$SESS" Tab
    sleep 0.5
    screen=$(tmux capture-pane -p -t "$SESS")
    for label in "$page" "$@"; do
        grep -q "$label" <<<"$screen" || fail "$page page is missing $label"
    done
}
check_page GRAINS DENSITY TEXTURE
check_page DRUMS BPM "MAP X" KICK SNARE HATS STOP
check_page WARP CARRIER ALGO MIX XFADE VOCODER
check_page MODS CYCLE SHAPE SHIFT "TO 1" DEPTH SYNC

# ? explains the selected setting; 3 jumps to mover 3.
tmux send-keys -t "$SESS" '?' 3
sleep 0.5
SCREEN5=$(tmux capture-pane -p -t "$SESS")
grep -q "Setting mover 3 moves" <<<"$SCREEN5" || fail "? help / mover digit did not show"
tmux send-keys -t "$SESS" '?'

# BREAKS: the slicer's knobs; no yt-dlp/ffmpeg here, so its banner says what it needs.
check_page BREAKS SLICES JUMP FILL SEQ FILTER VIEW NEEDS
# e: the break's own effects in place of the slicer knobs.
tmux send-keys -t "$SESS" e
sleep 0.5
for label in STUTTER DELAY SCRATCH LOSS PAN; do
    grep -q "$label" <<<"$(tmux capture-pane -p -t "$SESS")" || fail "BREAKS FX view is missing $label"
done
# RADIO (last tab): no yt-dlp/ffmpeg in this sandbox, so it says what it needs.
check_page RADIO VOL YOUTUBE NEEDS seek
# o switches a tab: DRUMS on, then the bar shows PLAY.
tmux send-keys -t "$SESS" Tab Tab Tab Tab Tab o
sleep 0.5
grep -q "PLAY" <<<"$(tmux capture-pane -p -t "$SESS")" || fail "o did not switch DRUMS on"
# P then 4 saves a preset; the bottom line confirms it.
tmux send-keys -t "$SESS" P 4
sleep 0.5
grep -q "SAVED PRESET 4" <<<"$(tmux capture-pane -p -t "$SESS")" || fail "P 4 did not confirm the preset"
sleep 3
tmux send-keys -t "$SESS" q
for _ in $(seq 1 20); do [ -f "$WORK/exit" ] && break; sleep 0.25; done

[ "$(cat "$WORK/exit" 2>/dev/null)" = "EXIT=0" ] || fail "tombola did not exit cleanly: $(cat "$WORK/exit" 2>/dev/null)"
grep -q -- '-icanon' "$WORK/stty" && fail "terminal left in cbreak mode after quit"
[ -f "$WORK/sink.done" ] || fail "audio sink was not closed on quit"
grep -qx -- '--demuxer-rawaudio-format=s16le' "$WORK/sink.args" 2>/dev/null || fail "sink not started as raw PCM player"

BYTES=$(stat -c %s "$WORK/sink.pcm" 2>/dev/null || echo 0)
RATE=$(sed -n 's/^--demuxer-rawaudio-rate=//p' "$WORK/sink.args"); CH=$(sed -n 's/^--demuxer-rawaudio-channels=//p' "$WORK/sink.args")
SECS=$(( BYTES / (${RATE:-22050} * ${CH:-1} * 2) ))
# ~10-12 s of run time: paced output must be near real time, not a burst (any engine format).
[ "$SECS" -ge 4 ] && [ "$SECS" -le 16 ] || fail "unexpected PCM length: $SECS s ($BYTES bytes at ${RATE}Hz x$CH)"
PEAK=$(python3 -c "
import sys
from array import array
raw = open(sys.argv[1], 'rb').read()
print(max(map(abs, array('h', raw[:len(raw) // 2 * 2])), default=0))" "$WORK/sink.pcm")
[ "$PEAK" -gt 500 ] || fail "PCM is silent (peak $PEAK)"

grep -q '"grav": 40' "$WORK/home/.config/play-tombola.json" 2>/dev/null || fail "GRAV change not persisted"
grep -q '"shape": "TRI"' "$WORK/home/.config/play-tombola.json" 2>/dev/null || fail "shape hotkey not persisted"
grep -q '"rings": 4' "$WORK/home/.config/play-tombola.json" 2>/dev/null || fail "RINGS change not persisted"
grep -q '"loop_seed": [0-9]' "$WORK/home/.config/play-tombola.json" 2>/dev/null || fail "chord loop seed not persisted"
grep -q '"loop_seed": [0-9]' "$WORK/home/.config/play-tombola-presets/slot-4.json" 2>/dev/null || fail "preset 4 not saved with its seed"

[ $FAIL -eq 0 ] && echo "PASS: tombola e2e (pcm=${SECS}s at ${RATE}Hz x$CH, peak=$PEAK)"
exit $FAIL
