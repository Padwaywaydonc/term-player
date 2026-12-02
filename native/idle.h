// IdleGate: lets an engine skip its DSP while it is silent. Once its output has
// stayed below kSilence for kSleepFrames it sleeps; a new hit wakes it. The DSP
// state it skips is a tail already under -100 dB, so nothing audible is lost.
#pragma once
#include <cmath>

struct IdleGate {
  static constexpr float kSilence = 1e-5f;     // -100 dB
  static constexpr int kSleepFrames = 4800;    // 100 ms at 48 kHz
  int quiet = 0;
  bool asleep() const { return quiet >= kSleepFrames; }
  void wake() { quiet = 0; }
  void listen(const float* l, const float* r, int n) {
    float peak = 0;
    for (int i = 0; i < n; ++i) peak = std::fmax(peak, std::fmax(std::fabs(l[i]), std::fabs(r[i])));
    quiet = peak < kSilence ? quiet + n : 0;
  }
};
