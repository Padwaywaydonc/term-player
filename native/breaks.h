// BREAKS: a sliced drum break played in time with the master clock.
//
// The loaded break (48 kHz stereo) is a loop region of `beats` beats, cut into
// slices by a table from Python: equal cuts, or cuts on the detected hits, each
// slice marked kick / snare. Each step of the break's clock (beats / slices
// long) starts a slice: the next in order, the sequence's slice for that step,
// or with JUMP's chance a random one. SLICE mode restarts every slice on its
// step, so the break follows the master tempo at its own pitch; REPITCH plays
// it faster or slower, like a record. Pads start a slice at once (and record it
// into the sequence when recording). Every (re)start crossfades from where the
// last one was, so cuts don't click.
//
// Per step each effect rolls its own chance (bits of Breaks::fx):
//   STUTTER retrigger 2-8x   REVERSE backwards       STOP  tape stop
//   CRUSH   bits + rate      DELAY   echo send       COMB  metallic comb
//   REPEAT  audio-rate loop  SCRATCH back and forth  SWEEP low-pass falls
//   FUZZ    hard drive       LOSS    worn tape       TIGHT cut short     PAN  L/R swing
// FILL raises JUMP and STUTTER over the last bar of a 4-bar phrase, when that
// phrase rolls one. ONLY plays just the kick or just the snare slices. KICK
// layers a synth kick under every kick slice.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

const int kBreakMaxSlices = 64;
const int kBreakSeqMax = 64;
const int kBreakTail = 96;             // 2 ms crossfade at every (re)start
const int kBreakDelayFrames = 48000 * 5;
const int kBreakCombFrames = 1024;

enum BreakFx {
  kFxStutter = 1, kFxReverse = 2, kFxStop = 4, kFxCrush = 8, kFxDelay = 16, kFxComb = 32,
  kFxRepeat = 64, kFxScratch = 128, kFxSweep = 256, kFxFuzz = 512, kFxLoss = 1024,
  kFxTight = 2048, kFxPan = 4096, kFxMuted = 8192
};
const int kBreakFxCount = 13;

struct BreakSettings {
  bool play;
  float level;
  float beats;                         // beats in the loop region
  int repitch;                         // 0 SLICE, 1 REPITCH
  float pitch;                         // semitones
  float jump;
  float chance[kBreakFxCount];         // per effect, in BreakFx bit order
  float filter, gate;                  // -1..1, 0..1
  float fill, kick;                    // FILL chance per phrase, KICK layer level
  int only;                            // 0 all, 1 kicks, 2 snares
  int seq_mode;                        // 0 off, 1 play, 2 record
  int seq_len;
};

struct BreakPad { int slice; bool record, stutter; };

struct Breaks {
  // --- the break (swapped in whole by the engine) ---
  std::vector<float> l, r;
  std::vector<int> starts;             // slice start frames
  std::vector<uint8_t> kinds;          // bits: 1 kick, 2 snare
  // --- the sequence (the engine copies it in and out under its lock) ---
  int seq[kBreakSeqMax];
  // --- voice ---
  long step_index = -1;
  int slice = 0, repeats = 1, fx = 0;
  double start_beat = 0;               // where the slice (re)started, in break beats
  long sub_index = -1;
  int sequential = 0;
  long phrase = -1;
  bool phrase_fill = false;
  double last_at = 0, last_vel = 0;
  float last_env = 0;
  double tail_at = 0, tail_vel = 0;
  float tail_gain = 0;
  int tail_left = 0;
  uint32_t rng = 0x9e3779b9u;
  // --- effect state ---
  float lp_l = 0, lp_r = 0, hold_l = 0, hold_r = 0, sweep_l = 0, sweep_r = 0, loss_l = 0, loss_r = 0;
  int hold_count = 0, loss_drop = 0;
  std::vector<float> delay_l = std::vector<float>(kBreakDelayFrames);
  std::vector<float> delay_r = std::vector<float>(kBreakDelayFrames);
  long delay_at = 0;
  float comb_l[kBreakCombFrames]{}, comb_r[kBreakCombFrames]{};
  int comb_at = 0;
  double kick_phase = 0;
  float kick_env = 0, kick_freq = 50;

  Breaks() { std::fill(seq, seq + kBreakSeqMax, -1); }

  float random() {                     // xorshift, [0, 1)
    rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5;
    return (rng >> 8) / 16777216.0f;
  }

  int slices() const { return int(starts.size()); }
  bool loaded() const { return l.size() > size_t(kBreakTail) * 4 && !starts.empty(); }
  double slice_frames(int k) const {
    long end = k + 1 < slices() ? starts[k + 1] : long(l.size());
    return double(std::max(1L, end - long(starts[k])));
  }

  // A (re)start: crossfade out of wherever the voice was.
  void restart() {
    tail_at = last_at; tail_vel = last_vel; tail_gain = last_env; tail_left = kBreakTail;
  }

  void start_slice(int k, double beat, const BreakSettings& s) {
    slice = std::max(0, std::min(slices() - 1, k));
    sequential = (slice + 1) % slices();
    start_beat = beat;
    sub_index = -1;
    if (s.kick > 0 && (kinds[slice] & 1) && !(fx & kFxMuted)) { kick_env = 1.0f; kick_freq = 160.0f; }
  }

  void roll_fx(const BreakSettings& s, bool fill) {
    static const int kRepeats[] = {2, 3, 4, 8};
    fx = 0;
    for (int b = 0; b < kBreakFxCount; ++b) {
      float chance = s.chance[b];
      if (fill && (1 << b) == kFxStutter) chance = std::max(chance, 0.5f);
      if (random() < chance) fx |= 1 << b;
    }
    repeats = fx & kFxRepeat ? (random() < 0.5f ? 16 : 32) : fx & kFxStutter ? kRepeats[int(random() * 4) % 4] : 1;
  }

  void new_step(long index, double step_beats, const BreakSettings& s) {
    int n = slices();
    if (index != step_index + 1) sequential = int(((index % n) + n) % n);   // a jump in time: find our place
    step_index = index;
    long ph = long(std::floor(index * step_beats / 16.0));                 // 4-bar phrases
    if (ph != phrase) { phrase = ph; phrase_fill = random() < s.fill; }
    bool fill = phrase_fill && std::fmod(index * step_beats, 16.0) >= 12.0;
    int next = sequential;
    int len = std::max(1, std::min(kBreakSeqMax, s.seq_len));
    int planned = s.seq_mode > 0 ? seq[((index % len) + len) % len] : -1;
    if (planned >= 0 && planned < n) next = planned;
    else if (random() < (fill ? std::max(s.jump, 0.6f) : s.jump)) next = int(random() * n) % n;
    roll_fx(s, fill);
    if ((s.only == 1 && !(kinds[next] & 1)) || (s.only == 2 && !(kinds[next] & 2))) fx |= kFxMuted;
    restart();
    start_slice(next, index * step_beats, s);
  }

  // A pad: the slice starts now (beat), and goes into the sequence when recording.
  void pad(const BreakPad& p, double beat, double step_beats, const BreakSettings& s) {
    int k = std::max(0, std::min(slices() - 1, p.slice));
    if (p.record && s.seq_mode == 2) {
      int len = std::max(1, std::min(kBreakSeqMax, s.seq_len));
      long at = long(std::floor(beat / step_beats + 0.5));      // the nearest step
      seq[((at % len) + len) % len] = k;
    }
    step_index = long(std::floor(beat / step_beats));          // this step is the pad's now
    fx = p.stutter ? kFxStutter : 0;
    repeats = p.stutter ? 4 : 1;
    restart();
    start_slice(k, beat, s);
  }

  float read(const std::vector<float>& d, double at) const {
    long n = long(d.size());
    double w = std::fmod(at, double(n));
    if (w < 0) w += n;
    long i = long(w);
    float f = float(w - i);
    return d[i] + (d[(i + 1) % n] - d[i]) * f;
  }

  void kick(float& out_l, float& out_r, float level) {
    if (kick_env < 1e-4f) return;
    kick_freq = 48.0f + (kick_freq - 48.0f) * 0.9985f;
    kick_phase += kick_freq / 48000.0;
    float x = level * kick_env * float(std::sin(2 * M_PI * kick_phase));
    kick_env *= 0.9995f;                // ~40 ms: a punchy layer, gone by the next slice
    out_l += x; out_r += x;
  }

  // n frames from beat b0 (in the break's clock), db beats per frame.
  void render(float* out_l, float* out_r, int n, double b0, double db, const BreakSettings& s,
              const std::vector<BreakPad>& pads) {
    if (!loaded() || s.beats <= 0) return;
    double step_beats = s.beats / slices();
    for (const BreakPad& p : pads) pad(p, b0, step_beats, s);
    if (!s.play || s.level <= 0) return;
    double step_frames = step_beats / std::max(1e-9, db);
    double pitch = std::pow(2.0, s.pitch / 12.0);
    float amount = std::fabs(s.filter);
    float cutoff = s.filter < 0 ? 16000.0f * std::pow(0.005f, amount) : 20.0f * std::pow(250.0f, amount);
    float k = 1.0f - std::exp(-2.0f * float(M_PI) * cutoff / 48000.0f);
    long delay_len = std::max(1L, std::min<long>(kBreakDelayFrames - 1, long(0.75 / db)));   // a dotted 8th
    for (int i = 0; i < n; ++i) {
      double b = b0 + db * i;
      long index = long(std::floor(b / step_beats));
      if (index != step_index) new_step(index, step_beats, s);
      double since = std::max(0.0, b - start_beat);               // beats since the slice started
      double gate_phase = since / step_beats;                     // 0..1 over a step's length
      double sub_len = step_beats / repeats;
      long sub = long(std::floor(since / sub_len));
      if (sub != sub_index) { if (sub_index >= 0) restart(); sub_index = sub; }
      double sub_phase = since / sub_len - sub;
      double t = sub_phase * sub_len / db;                        // output frames since this (re)start
      double slice_len = slice_frames(slice);
      double speed = (s.repitch ? slice_len / step_frames : 1.0) * pitch;
      if (fx & kFxLoss) speed *= 1.0 + 0.004 * std::sin(2 * M_PI * b * 2);
      double travel = fx & kFxStop ? t * (1.0 - 0.5 * sub_phase) : t;
      double offset = travel * speed;
      if (fx & kFxScratch) offset += 0.12 * slice_len * std::sin(2 * M_PI * 2 * sub_phase);
      double start = starts[slice];
      double at = fx & kFxReverse ? start + slice_len - 1 - offset : start + offset;
      float env = float(std::min(1.0, t / kBreakTail));
      float gate = fx & kFxTight ? std::min(s.gate, 0.35f) : s.gate;
      if (gate_phase > gate) env = 0.0f;
      else env *= float(std::min(1.0, (gate - gate_phase) * step_frames / kBreakTail));
      // A slice that runs out before its step (slower tempo, PITCH up) stops there: it never
      // plays into the next slice's hit.
      env *= float(std::max(0.0, std::min(1.0, (slice_len - std::max(0.0, offset)) / kBreakTail)));
      if (fx & kFxMuted) env = 0.0f;
      float xl = env > 0 ? env * read(l, at) : 0.0f, xr = env > 0 ? env * read(r, at) : 0.0f;
      last_vel = at - last_at; last_at = at; last_env = env;
      if (tail_left > 0) {                                        // the last (re)start fading out
        float g = tail_gain * tail_left / float(kBreakTail);
        tail_at += tail_vel;
        xl += g * read(l, tail_at); xr += g * read(r, tail_at);
        --tail_left;
      }
      effects(xl, xr, gate_phase, s, k);
      kick(xl, xr, s.kick);
      // DELAY: a step's sound goes into a ping-pong echo that rings on after it.
      long from = (delay_at - delay_len + kBreakDelayFrames) % kBreakDelayFrames;
      float dl = delay_l[from], dr = delay_r[from];
      float send = fx & kFxDelay ? 1.0f : 0.0f;
      delay_l[delay_at] = send * xl + 0.45f * dr;
      delay_r[delay_at] = send * xr + 0.45f * dl;
      delay_at = (delay_at + 1) % kBreakDelayFrames;
      out_l[i] += s.level * (xl + 0.6f * dl);
      out_r[i] += s.level * (xr + 0.6f * dr);
    }
  }

  void effects(float& xl, float& xr, double phase, const BreakSettings& s, float k) {
    if (fx & kFxCrush) {
      if (hold_count-- <= 0) { hold_l = xl; hold_r = xr; hold_count = 5; }
      xl = std::round(hold_l * 24.0f) / 24.0f;
      xr = std::round(hold_r * 24.0f) / 24.0f;
    }
    if (fx & kFxFuzz) { xl = 0.5f * std::tanh(5.0f * xl); xr = 0.5f * std::tanh(5.0f * xr); }
    if (fx & kFxLoss) {                // worn tape: dull, and now and then a dropout
      loss_l += 0.25f * (xl - loss_l); loss_r += 0.25f * (xr - loss_r);
      if (loss_drop > 0) --loss_drop;
      else if (random() < 0.0004f) loss_drop = 200 + int(random() * 600);
      float g = loss_drop > 0 ? 0.15f : 1.0f;
      xl = g * loss_l; xr = g * loss_r;
    }
    if (fx & kFxSweep) {               // low-pass falling from open to ~200 Hz over the step
      float cut = 12000.0f * std::pow(0.017f, float(std::min(1.0, phase)));
      float ks = 1.0f - std::exp(-2.0f * float(M_PI) * cut / 48000.0f);
      sweep_l += ks * (xl - sweep_l); sweep_r += ks * (xr - sweep_r);
      xl = sweep_l; xr = sweep_r;
    } else {
      sweep_l = xl; sweep_r = xr;
    }
    if (fx & kFxComb) {                // ~4 ms comb, a little apart left and right
      float yl = xl + 0.8f * comb_l[(comb_at - 190 + kBreakCombFrames) % kBreakCombFrames];
      float yr = xr + 0.8f * comb_r[(comb_at - 230 + kBreakCombFrames) % kBreakCombFrames];
      comb_l[comb_at] = yl; comb_r[comb_at] = yr;
      xl = 0.5f * yl; xr = 0.5f * yr;
    } else {
      comb_l[comb_at] = comb_r[comb_at] = 0.0f;
    }
    comb_at = (comb_at + 1) % kBreakCombFrames;
    if (fx & kFxPan) {
      float p = 0.5f + 0.5f * float(std::sin(2 * M_PI * phase));
      xl *= 2 * (1 - p); xr *= 2 * p;
    }
    lp_l += k * (xl - lp_l); lp_r += k * (xr - lp_r);
    if (s.filter < -0.01f) { xl = lp_l; xr = lp_r; }
    else if (s.filter > 0.01f) { xl -= lp_l; xr -= lp_r; }
  }
};
