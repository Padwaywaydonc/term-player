// BREAKS analysis: tempo, loop length and drum hits of a decoded break.
//
// The onset envelope is the rise in log energy of three bands per 256-frame
// hop: low (kick), high (snare/hats) and full. Its autocorrelation gives
//   - the tempo: the beat period whose multiples (beat, half bar, bar) line up
//     best, weighted towards ~120 BPM so octave mistakes lose;
//   - the loop: for uploads that repeat the break, the repeat period, which
//     pins the tempo exactly once the number of bars is chosen.
// Hits are envelope peaks; a peak whose low band dominates is a kick, one
// whose high band does is a snare.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace {

const int kRate = 48000;
const int kHop = 256;
const double kHopS = double(kHop) / kRate;

struct Envelope {
  std::vector<float> full, low, high;  // onset strength per hop
};

Envelope envelope(const int16_t* pcm, int frames) {
  Envelope e;
  float lp = 0, hp_lp = 0;
  const float k_low = 1.0f - std::exp(-2.0f * float(M_PI) * 150.0f / kRate);
  const float k_high = 1.0f - std::exp(-2.0f * float(M_PI) * 2500.0f / kRate);
  float prev[3] = {0, 0, 0};
  for (int h = 0; h + kHop <= frames; h += kHop) {
    double sum[3] = {0, 0, 0};
    for (int i = h; i < h + kHop; ++i) {
      float x = 0.5f * (pcm[2 * i] + pcm[2 * i + 1]) / 32768.0f;
      lp += k_low * (x - lp);
      hp_lp += k_high * (x - hp_lp);
      float hi = x - hp_lp;
      sum[0] += x * x; sum[1] += lp * lp; sum[2] += hi * hi;
    }
    float now[3];
    for (int b = 0; b < 3; ++b) now[b] = std::log(1.0f + 1000.0f * float(sum[b] / kHop));
    e.full.push_back(std::max(0.0f, now[0] - prev[0]));
    e.low.push_back(std::max(0.0f, now[1] - prev[1]));
    e.high.push_back(std::max(0.0f, now[2] - prev[2]));
    std::copy(now, now + 3, prev);
  }
  return e;
}

// Normalised autocorrelation of the onset strength, lags 0..max_lag.
std::vector<double> autocorr(const std::vector<float>& x, int max_lag) {
  int n = int(x.size());
  double mean = 0;
  for (float v : x) mean += v;
  mean /= std::max(1, n);
  std::vector<double> ac(max_lag + 1, 0.0);
  for (int lag = 0; lag <= max_lag && lag < n; ++lag) {
    double s = 0;
    for (int i = 0; i + lag < n; ++i) s += (x[i] - mean) * (x[i + lag] - mean);
    ac[lag] = s / (n - lag);
  }
  double zero = ac[0] > 0 ? ac[0] : 1;
  for (double& v : ac) v /= zero;
  return ac;
}

double at(const std::vector<double>& ac, double lag) {
  int i = int(lag);
  if (i < 0 || i + 1 >= int(ac.size())) return 0;
  double f = lag - i;
  return ac[i] * (1 - f) + ac[i + 1] * f;
}

// The frame a hit found in hop i starts on: the first sample (from the hop before) at a
// third of the loudest one up to the end of the next hop.
int onset_frame(const int16_t* pcm, int frames, int hop) {
  int from = std::max(0, (hop - 1) * kHop), to = std::min(frames, (hop + 2) * kHop);
  int peak = 0;
  for (int i = from; i < to; ++i) peak = std::max(peak, std::abs(pcm[2 * i] + pcm[2 * i + 1]));
  for (int i = from; i < to; ++i)
    if (3 * std::abs(pcm[2 * i] + pcm[2 * i + 1]) >= peak) return std::max(0, i - 24);   // 0.5 ms early
  return from;
}

}  // namespace

extern "C" {

// Tempo (BPM) of a 48 kHz stereo s16 break. *loop_s: the repeat period in seconds
// when the audio repeats itself clearly (0 otherwise).
float tc_break_tempo(const int16_t* pcm, int frames, float* loop_s) {
  Envelope e = envelope(pcm, frames);
  int n = int(e.full.size());
  *loop_s = 0;
  if (n < 64) return 120.0f;
  int max_lag = std::min(n / 2, int(12.0 / kHopS));
  std::vector<double> ac = autocorr(e.full, max_lag);
  double best = -1e9, bpm = 120;
  for (double b = 60; b <= 200; b += 0.25) {
    double lag = 60.0 / b / kHopS;
    double score = at(ac, lag) + 0.5 * at(ac, 2 * lag) + 0.5 * at(ac, 4 * lag);
    double octaves = std::log2(b / 120.0);
    score *= std::exp(-0.5 * octaves * octaves / (0.8 * 0.8));
    if (score > best) { best = score; bpm = b; }
  }
  // A repeating upload: the strongest long lag (1.5 s and up) well above the rest.
  int lo = int(1.5 / kHopS);
  double peak = 0;
  for (int lag = lo; lag <= max_lag; ++lag) peak = std::max(peak, ac[lag]);
  if (peak > 0.5) {
    for (int lag = lo; lag <= max_lag; ++lag) {
      if (ac[lag] >= 0.9 * peak && ac[lag] >= ac[lag - 1] && ac[lag] >= ac[std::min(max_lag, lag + 1)]) {
        // Parabolic refinement of the peak position.
        double a = ac[lag - 1], b = ac[lag], c = ac[std::min(max_lag, lag + 1)];
        double d = (a - 2 * b + c) != 0 ? 0.5 * (a - c) / (a - 2 * b + c) : 0;
        *loop_s = float((lag + d) * kHopS);
        break;
      }
    }
  }
  return float(bpm);
}

// Drum hits: up to max onset positions (frames) with kind bits 1 kick, 2 snare.
int tc_break_hits(const int16_t* pcm, int frames, int* pos, uint8_t* kind, int max) {
  Envelope e = envelope(pcm, frames);
  int n = int(e.full.size()), count = 0;
  float top = 0;
  for (float v : e.full) top = std::max(top, v);
  float top_low = 0, top_high = 0;
  for (int i = 0; i < n; ++i) { top_low = std::max(top_low, e.low[i]); top_high = std::max(top_high, e.high[i]); }
  const int gap = int(0.07 / kHopS);           // hits at least 70 ms apart
  int last = -gap;
  auto band = [&](const std::vector<float>& b, int i) {     // bands can peak a hop off the full one
    return std::max({b[std::max(0, i - 1)], b[i], b[std::min(n - 1, i + 1)]});
  };
  for (int i = 0; i < n && count < max; ++i) {
    float v = e.full[i];
    float before = i > 0 ? e.full[i - 1] : 0.0f, after = i + 1 < n ? e.full[i + 1] : 0.0f;
    if (v < 0.25f * top || v < before || v < after || i - last < gap) continue;
    float low = band(e.low, i) / std::max(1e-6f, top_low);
    float high = band(e.high, i) / std::max(1e-6f, top_high);
    uint8_t k = 0;
    if (low > 0.45f && low > 0.8f * high) k |= 1;
    if (high > 0.45f && high > 0.8f * low) k |= 2;
    pos[count] = onset_frame(pcm, frames, i);
    kind[count] = k;
    ++count;
    last = i;
  }
  return count;
}

}  // extern "C"
