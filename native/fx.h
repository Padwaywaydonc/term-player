// FX: one effect slot of the FX tab. Three of these run in parallel, each fed
// by any mix of the sources (balls, rings, grains, drums, breaks, radio).
//
// Space types (REVERB, DELAY, CHORUS, SHIMMER) are sends: the core adds their
// wet output to the mix. Insert types (FILTER, WARP, CRUSH) replace the sound
// they take: the core ducks those sources by MIX, so MIX works as dry/wet.
// Each slot owns its own DSP, built from the vendored reverb and pitch shifter
// (clouds), the ensemble (rings), the modulator (warps, see warp.h) and stmlib's
// state-variable filter.
#pragma once

enum FxType { kSlotOff, kSlotReverb, kSlotDelay, kSlotChorus, kSlotShimmer, kSlotFilter, kSlotWarp, kSlotCrush, kSlotTypes };

inline bool slot_is_insert(int type) { return type == kSlotFilter || type == kSlotWarp || type == kSlotCrush; }

const int kFxSources = 6;              // balls, rings, grains, drums, breaks, radio (bit order of fx_in)
const int kFxBalls = 0;
const float kFxDelayMaxS = 2.5f;       // longer clock divisions fold down by octaves to fit

// Delay divisions, in beats (DELAY's TIME knob picks one; tombola/params.py FX_DIVISIONS names them).
const int kFxDivisions = 9;
const float kFxDivisionBeats[kFxDivisions] = {0.25f, 1.0f / 3, 0.5f, 0.75f, 2.0f / 3, 1.0f, 1.5f, 2.0f, 4.0f};
// SHIMMER intervals, in semitones (its PITCH knob picks one).
const int kFxIntervals = 6;
const float kFxIntervalSemis[kFxIntervals] = {-12.0f, 5.0f, 7.0f, 12.0f, 19.0f, 24.0f};

inline int fx_pick(float knob, int count) {
  int i = int(knob * count);
  return i < 0 ? 0 : (i >= count ? count - 1 : i);
}

struct FxSlot {
  void init();
  ~FxSlot();
  void reset();                        // silence the slot's memory (on a TYPE change)
  // in: the slot's input (its sources summed); mod: the balls (mono), WARP's modulator.
  // carrier: WARP has a carrier among its sources (else its oscillator plays at note).
  // Writes the wet signal to out (n <= 48). beat_s: seconds per beat of the master clock.
  void render(int type, const float* in_l, const float* in_r, const float* mod, bool carrier,
              float* out_l, float* out_r, int n, float p1, float p2, float p3, float beat_s, float note);
 private:
  struct Impl;
  Impl* impl = nullptr;
};
