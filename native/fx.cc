// See fx.h. Its own translation unit: the vendored headers' table macros stay apart.
#include "fx.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>

#include "clouds/dsp/frame.h"
#include "clouds/dsp/fx/pitch_shifter.h"
#include "clouds/dsp/fx/reverb.h"
#include "rings/dsp/fx/ensemble.h"
#include "stmlib/dsp/filter.h"
#include "warp.h"

namespace {

const float kRate = 48000.0f;
const int kDelayFrames = int(kFxDelayMaxS * 48000) + 64;
const float kDelayFeedbackMax = 0.92f;
const float kShimmerFeedbackMax = 0.7f;
const float kReverbOut = 0.9f;         // measured: the wet tail sits about level with its dry input
const float kChorusDepth = 0.35f;

inline float clamp01(float x) { return std::max(0.0f, std::min(1.0f, x)); }

}  // namespace

struct FxSlot::Impl {
  uint16_t reverb_buffer[16384];
  uint16_t shifter_buffer[4096];
  uint16_t ensemble_buffer[4096];
  clouds::Reverb reverb;
  clouds::PitchShifter shifter;
  rings::Ensemble ensemble;
  Warp warp;
  stmlib::Svf filter[2];
  float delay_l[kDelayFrames], delay_r[kDelayFrames];
  int write = 0;
  float delay_frames = 0;              // smoothed delay time: time changes glide, no zipper
  float tone_l = 0, tone_r = 0;        // one-pole in the delay's feedback loop
  float shimmer_l = 0, shimmer_r = 0;  // SHIMMER's last wet sample, fed back into the shifter
  float hold_l = 0, hold_r = 0, hold_phase = 0;   // CRUSH's sample-rate reduction

  void init() {
    reverb.Init(reverb_buffer);
    shifter.Init(shifter_buffer);
    ensemble.Init(ensemble_buffer);
    warp.init();
    for (auto& f : filter) f.Init();
    clear();
  }

  void clear() {
    std::memset(reverb_buffer, 0, sizeof(reverb_buffer));
    std::memset(shifter_buffer, 0, sizeof(shifter_buffer));
    std::memset(ensemble_buffer, 0, sizeof(ensemble_buffer));
    std::fill(delay_l, delay_l + kDelayFrames, 0.0f);
    std::fill(delay_r, delay_r + kDelayFrames, 0.0f);
    tone_l = tone_r = shimmer_l = shimmer_r = hold_l = hold_r = hold_phase = 0;
    delay_frames = 0;
    for (auto& f : filter) f.Init();
  }

  void reverb_wet(const float* in_l, const float* in_r, float* out_l, float* out_r, int n,
                  float size, float damp, float diffusion) {
    clouds::FloatFrame frames[48];
    for (int i = 0; i < n; ++i) { frames[i].l = in_l[i]; frames[i].r = in_r[i]; }
    reverb.set_amount(1.0f);           // wet only: the core keeps the dry sound
    reverb.set_input_gain(0.2f);
    reverb.set_time(0.5f + 0.48f * clamp01(size));
    reverb.set_lp(0.92f - 0.6f * clamp01(damp));
    reverb.set_diffusion(0.45f + 0.35f * clamp01(diffusion));
    reverb.Process(frames, n);
    for (int i = 0; i < n; ++i) { out_l[i] = kReverbOut * frames[i].l; out_r[i] = kReverbOut * frames[i].r; }
  }

  // Ping-pong delay locked to the clock: TIME picks a division, FEEDBACK how long it repeats,
  // TONE darkens (low) or thins (high) each repeat.
  void delay(const float* in_l, const float* in_r, float* out_l, float* out_r, int n,
             float time, float feedback, float tone, float beat_s) {
    float seconds = kFxDivisionBeats[fx_pick(time, kFxDivisions)] * beat_s;
    while (seconds > kFxDelayMaxS) seconds *= 0.5f;
    float target = std::max(48.0f, seconds * kRate);
    if (delay_frames <= 0) delay_frames = target;
    float fb = kDelayFeedbackMax * clamp01(feedback);
    float lp = 0.05f + 0.9f * clamp01(tone);
    for (int i = 0; i < n; ++i) {
      delay_frames += 0.0005f * (target - delay_frames);         // ~40 ms glide
      float pos = write - delay_frames;
      while (pos < 0) pos += kDelayFrames;
      int a = int(pos), b = (a + 1) % kDelayFrames;
      float frac = pos - a;
      float tap_l = delay_l[a] + (delay_l[b] - delay_l[a]) * frac;
      float tap_r = delay_r[a] + (delay_r[b] - delay_r[a]) * frac;
      tone_l += lp * (tap_l - tone_l);
      tone_r += lp * (tap_r - tone_r);
      float mono = 0.5f * (in_l[i] + in_r[i]);
      delay_l[write] = std::tanh(mono + fb * tone_r);           // ping-pong: each side repeats the other
      delay_r[write] = std::tanh(fb * tone_l);
      write = (write + 1) % kDelayFrames;
      out_l[i] = tap_l;
      out_r[i] = tap_r;
    }
  }

  void chorus(const float* in_l, const float* in_r, float* out_l, float* out_r, int n, float depth) {
    for (int i = 0; i < n; ++i) { out_l[i] = in_l[i]; out_r[i] = in_r[i]; }
    ensemble.set_amount(1.0f);
    ensemble.set_depth(kChorusDepth + (1.0f - kChorusDepth) * clamp01(depth));
    ensemble.Process(out_l, out_r, n);
    for (int i = 0; i < n; ++i) {      // the ensemble keeps half its dry input: leave only the moving copies
      out_l[i] -= 0.5f * in_l[i];
      out_r[i] -= 0.5f * in_r[i];
    }
  }

  // Shifted up (or down) an interval, into a reverb, and round again: the classic shimmer pad.
  void shimmer(const float* in_l, const float* in_r, float* out_l, float* out_r, int n,
               float pitch, float size, float feedback) {
    clouds::FloatFrame frames[48];
    float fb = kShimmerFeedbackMax * clamp01(feedback);
    for (int i = 0; i < n; ++i) { frames[i].l = in_l[i] + fb * shimmer_l; frames[i].r = in_r[i] + fb * shimmer_r; }
    shifter.set_ratio(std::pow(2.0f, kFxIntervalSemis[fx_pick(pitch, kFxIntervals)] / 12.0f));
    shifter.set_size(0.8f);
    shifter.Process(frames, n);
    float l[48], r[48];
    for (int i = 0; i < n; ++i) { l[i] = frames[i].l; r[i] = frames[i].r; }
    reverb_wet(l, r, out_l, out_r, n, 0.5f + 0.5f * clamp01(size), 0.3f, 0.7f);
    for (int i = 0; i < n; ++i) { out_l[i] = std::tanh(out_l[i]); out_r[i] = std::tanh(out_r[i]); }
    shimmer_l = out_l[n - 1];
    shimmer_r = out_r[n - 1];
  }

  // CUTOFF 20 Hz .. ~12 kHz, RESONANCE up to a ringing peak, MODE low-, band- or high-pass.
  void filter_wet(const float* in_l, const float* in_r, float* out_l, float* out_r, int n,
                  float cutoff, float resonance, float mode) {
    float hz = 20.0f * std::pow(2.0f, 9.2f * clamp01(cutoff));
    float q = 0.6f + 14.0f * clamp01(resonance) * clamp01(resonance);
    for (auto& f : filter) f.set_f_q<stmlib::FREQUENCY_ACCURATE>(std::min(0.24f, hz / kRate), q);
    int m = fx_pick(mode, 3);
    float level = 1.0f / std::sqrt(q);   // resonance adds a peak, not overall loudness
    for (int i = 0; i < n; ++i) {
      float l = in_l[i], r = in_r[i];
      if (m == 0) { l = filter[0].Process<stmlib::FILTER_MODE_LOW_PASS>(l); r = filter[1].Process<stmlib::FILTER_MODE_LOW_PASS>(r); }
      else if (m == 1) { l = filter[0].Process<stmlib::FILTER_MODE_BAND_PASS>(l); r = filter[1].Process<stmlib::FILTER_MODE_BAND_PASS>(r); }
      else { l = filter[0].Process<stmlib::FILTER_MODE_HIGH_PASS>(l); r = filter[1].Process<stmlib::FILTER_MODE_HIGH_PASS>(r); }
      out_l[i] = std::tanh(level * l);
      out_r[i] = std::tanh(level * r);
    }
  }

  // BITS 16 .. 3, RATE: hold each sample up to 32 frames, DRIVE: saturate first.
  void crush(const float* in_l, const float* in_r, float* out_l, float* out_r, int n,
             float bits, float rate, float drive) {
    float levels = std::pow(2.0f, 16.0f - 13.0f * clamp01(bits)) * 0.5f;
    float step = 1.0f / (1.0f + 31.0f * clamp01(rate) * clamp01(rate));
    float gain = 1.0f + 8.0f * clamp01(drive);
    float norm = 1.0f / gain;          // unity for quiet sounds: DRIVE changes grit, not loudness
    for (int i = 0; i < n; ++i) {
      hold_phase += step;
      if (hold_phase >= 1.0f) {
        hold_phase -= 1.0f;
        hold_l = std::round(norm * std::tanh(gain * in_l[i]) * levels) / levels;
        hold_r = std::round(norm * std::tanh(gain * in_r[i]) * levels) / levels;
      }
      out_l[i] = hold_l;
      out_r[i] = hold_r;
    }
  }
};

void FxSlot::init() { impl = new Impl(); impl->init(); }

FxSlot::~FxSlot() { delete impl; }

void FxSlot::reset() { impl->clear(); }

void FxSlot::render(int type, const float* in_l, const float* in_r, const float* mod, bool carrier,
                    float* out_l, float* out_r, int n, float p1, float p2, float p3, float beat_s, float note) {
  Impl& s = *impl;
  switch (type) {
    case kSlotReverb: s.reverb_wet(in_l, in_r, out_l, out_r, n, p1, p2, p3); break;
    case kSlotDelay: s.delay(in_l, in_r, out_l, out_r, n, p1, p2, p3, beat_s); break;
    case kSlotChorus: s.chorus(in_l, in_r, out_l, out_r, n, p1); break;
    case kSlotShimmer: s.shimmer(in_l, in_r, out_l, out_r, n, p1, p2, p3); break;
    case kSlotFilter: s.filter_wet(in_l, in_r, out_l, out_r, n, p1, p2, p3); break;
    case kSlotCrush: s.crush(in_l, in_r, out_l, out_r, n, p1, p2, p3); break;
    case kSlotWarp: {                    // the balls bend the slot's sources (or its own oscillator)
      float c[48], w[48];
      for (int i = 0; i < n; ++i) c[i] = 0.5f * (in_l[i] + in_r[i]);
      s.warp.render(carrier ? 0 : 2, c, mod, w, n, p1, p2, 0.6f + 0.4f * clamp01(p3), note);
      for (int i = 0; i < n; ++i) out_l[i] = out_r[i] = w[i];
      break;
    }
    default:
      for (int i = 0; i < n; ++i) out_l[i] = out_r[i] = 0.0f;
  }
}
