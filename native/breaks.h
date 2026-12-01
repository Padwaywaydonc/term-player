// BREAKS: a sliced drum break played in time with the master clock.
//
// The loaded break (48 kHz stereo) is a loop region of `beats` beats cut into
// `slices` equal slices. Each step of the break's clock (one slice long) starts
// a slice: the next one in order, or with JUMP's chance a random one. Every
// slice restarts on its step, so the break follows the master tempo without
// changing pitch (SLICE mode); REPITCH plays it faster or slower instead, like
// a record. Per step, each effect rolls its own chance:
//   STUTTER  retrigger the slice 2, 3, 4 or 8 times within the step
//   REVERSE  play the slice backwards
//   STOP     tape stop: the slice slows to a halt over the step
//   CRUSH    bit and sample-rate reduction
// FILTER tilts a low-pass (below 0) or high-pass (above 0); GATE cuts each step short.
// Positions are worked out from the step phase alone, so nothing drifts.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

const int kBreakMaxSlices = 32;
const int kBreakFade = 96;             // 2 ms de-click at every (re)start and gate end

struct BreakStep {
  int slice = 0;
  int repeats = 1;                     // STUTTER: restarts within the step
  bool reverse = false, stop = false, crush = false;
};

struct BreakSettings {
  bool play;
  float level;
  float beats;                         // beats in the loop region
  int slices;
  int repitch;                         // 0 SLICE, 1 REPITCH
  float pitch;                         // semitones
  float jump, stutter, reverse, stop, crush;   // chances 0..1
  float filter;                        // -1 low-pass .. 0 open .. 1 high-pass
  float gate;                          // 0..1 of each step sounding
};

struct Breaks {
  std::vector<float> l, r;             // the loop region, audio thread only
  long step_index = -1;
  BreakStep step;
  int sequential = 0;                  // the slice the break would play next in order
  uint32_t rng = 0x9e3779b9u;
  float lp_l = 0, lp_r = 0, hold_l = 0, hold_r = 0;
  int hold_count = 0;

  float random() {                     // xorshift, [0, 1)
    rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5;
    return (rng >> 8) / 16777216.0f;
  }

  bool loaded() const { return l.size() > size_t(kBreakFade) * 4; }

  void new_step(long index, const BreakSettings& s) {
    int slices = std::max(1, std::min(kBreakMaxSlices, s.slices));
    if (index != step_index + 1) sequential = int(index % slices);   // a jump in time: find our place
    step_index = index;
    step.slice = random() < s.jump ? int(random() * slices) % slices : sequential % slices;
    sequential = (step.slice + 1) % slices;
    static const int kRepeats[] = {2, 3, 4, 8};
    step.repeats = random() < s.stutter ? kRepeats[int(random() * 4) % 4] : 1;
    step.reverse = random() < s.reverse;
    step.stop = random() < s.stop;
    step.crush = random() < s.crush;
  }

  float read(const std::vector<float>& d, double at) const {
    long n = long(d.size());
    double w = std::fmod(at, double(n));
    if (w < 0) w += n;
    long i = long(w);
    float f = float(w - i);
    return d[i] + (d[(i + 1) % n] - d[i]) * f;
  }

  // n frames from beat b0 (in the break's clock), db beats per frame.
  void render(float* out_l, float* out_r, int n, double b0, double db, const BreakSettings& s) {
    if (!s.play || !loaded() || s.beats <= 0 || s.level <= 0) return;
    int slices = std::max(1, std::min(kBreakMaxSlices, s.slices));
    double step_beats = s.beats / slices;
    double slice_frames = double(l.size()) / slices;
    double step_frames = step_beats / std::max(1e-9, db);          // output frames per step
    double speed = (s.repitch ? slice_frames / step_frames : 1.0) * std::pow(2.0, s.pitch / 12.0);
    // HP above 0, LP below: a one-pole whose cutoff sweeps ~80 Hz .. 16 kHz.
    float amount = std::fabs(s.filter);
    float cutoff = s.filter < 0 ? 16000.0f * std::pow(0.005f, amount) : 20.0f * std::pow(250.0f, amount);
    float k = 1.0f - std::exp(-2.0f * float(M_PI) * cutoff / 48000.0f);
    for (int i = 0; i < n; ++i) {
      double b = b0 + db * i;
      long index = long(std::floor(b / step_beats));
      if (index != step_index) new_step(index, s);
      double phase = b / step_beats - index;                        // 0..1 through the step
      double sub = phase * step.repeats;
      double sub_phase = sub - std::floor(sub);                     // 0..1 through this restart
      double sub_frames = step_frames / step.repeats;
      double t = sub_phase * sub_frames;                            // output frames since (re)start
      double travel = step.stop ? t * (1.0 - 0.5 * sub_phase) : t;  // tape stop: speed falls to 0
      double offset = travel * speed;
      double start = step.slice * slice_frames;
      double at = step.reverse ? start + slice_frames - 1 - offset : start + offset;
      float env = float(std::min(1.0, std::min(t, sub_frames - t) / kBreakFade));
      // A slice that runs out before its step (slower tempo, PITCH up) stops there: it never
      // plays into the next slice's hit.
      env *= float(std::max(0.0, std::min(1.0, (slice_frames - offset) / kBreakFade)));
      if (phase > s.gate) env = 0.0f;
      else env *= float(std::min(1.0, (s.gate - phase) * step_frames / kBreakFade));
      float xl = read(l, at), xr = read(r, at);
      if (step.crush) {
        if (hold_count-- <= 0) { hold_l = xl; hold_r = xr; hold_count = 5; }
        xl = std::round(hold_l * 24.0f) / 24.0f;
        xr = std::round(hold_r * 24.0f) / 24.0f;
      }
      lp_l += k * (xl - lp_l); lp_r += k * (xr - lp_r);
      if (s.filter < -0.01f) { xl = lp_l; xr = lp_r; }
      else if (s.filter > 0.01f) { xl -= lp_l; xr -= lp_r; }
      out_l[i] += s.level * env * xl;
      out_r[i] += s.level * env * xr;
    }
  }
};
