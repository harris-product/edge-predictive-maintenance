// Vibration features and baseline detector for the ESP32.
//
// Plain C++ with no Arduino dependencies, so it compiles on a laptop too:
// tests/test_firmware_parity.py builds it with g++ and checks every number
// against the Python reference in src/vibemon/. Keep the two in step.
#pragma once

#include <algorithm>
#include <cmath>
#include <complex>
#include <cstddef>
#include <vector>

namespace vibemon {

constexpr float kFsHz = 1000.0f;
constexpr std::size_t kWindow = 1024;  // must be a power of two
constexpr std::size_t kNumFeatures = 7;
constexpr float kBands[4][2] = {{10, 40}, {40, 90}, {90, 250}, {250, 500}};
static const char* const kFeatureNames[kNumFeatures] = {
    "rms", "crest", "kurtosis", "band_10_40", "band_40_90", "band_90_250", "band_250_500"};

using Features = float[kNumFeatures];

// In-place iterative radix-2 FFT.
inline void fft(std::vector<std::complex<float>>& a) {
  const std::size_t n = a.size();
  for (std::size_t i = 1, j = 0; i < n; ++i) {
    std::size_t bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) std::swap(a[i], a[j]);
  }
  for (std::size_t len = 2; len <= n; len <<= 1) {
    const float ang = -2.0f * static_cast<float>(M_PI) / static_cast<float>(len);
    const std::complex<float> wl(std::cos(ang), std::sin(ang));
    for (std::size_t i = 0; i < n; i += len) {
      std::complex<float> w(1.0f, 0.0f);
      for (std::size_t k = 0; k < len / 2; ++k) {
        const auto u = a[i + k];
        const auto v = a[i + k + len / 2] * w;
        a[i + k] = u + v;
        a[i + k + len / 2] = u - v;
        w *= wl;
      }
    }
  }
}

// x: acceleration in g, length n (power of two). DC is removed here.
inline void extract(const float* x, std::size_t n, float fs, Features out) {
  double mean = 0;
  for (std::size_t i = 0; i < n; ++i) mean += x[i];
  mean /= n;

  double m2 = 0, m4 = 0, peak = 0;
  std::vector<std::complex<float>> buf(n);
  for (std::size_t i = 0; i < n; ++i) {
    const double d = x[i] - mean;
    m2 += d * d;
    m4 += d * d * d * d;
    peak = std::max(peak, std::fabs(d));
    const double hann = 0.5 - 0.5 * std::cos(2.0 * M_PI * i / n);
    buf[i] = std::complex<float>(static_cast<float>(d * hann), 0.0f);
  }
  m2 /= n;
  m4 /= n;
  const double rms = std::sqrt(m2);
  out[0] = static_cast<float>(rms);
  out[1] = rms > 0 ? static_cast<float>(peak / rms) : 0.0f;
  out[2] = m2 > 0 ? static_cast<float>(m4 / (m2 * m2)) : 0.0f;

  fft(buf);
  for (int b = 0; b < 4; ++b) {
    double e = 0;
    for (std::size_t k = 0; k <= n / 2; ++k) {
      const double f = k * fs / n;
      if (f >= kBands[b][0] && f < kBands[b][1]) e += std::norm(buf[k]) / n;
    }
    out[3 + b] = static_cast<float>(e);
  }
}

// Robust baseline: per-feature median and MAD from healthy windows.
class Detector {
 public:
  float threshold = 6.0f;
  int consecutive = 3;          // windows above threshold to alarm, and below clear to clear
  float clear_threshold = 4.5f;  // a latched alarm clears only once the score stays below this
  float idle_ratio = 0.2f;  // RMS below this fraction of baseline RMS = machine stopped
  float flat_rms = 5e-4f;   // RMS (g) below this = flat-lined sensor (noise floor is ~4 mg)

  bool trained() const { return trained_; }

  // Learns the baseline, ignoring flat-lined (sensor fault) windows and windows where the
  // machine was stopped (RMS below idle_ratio x the 90th percentile RMS, so a machine that
  // was off for most of the learning phase still can't become the baseline). Returns false,
  // and stays untrained, if fewer than 10 usable windows remain.
  bool fit(const std::vector<std::vector<float>>& baseline) {
    std::vector<const std::vector<float>*> live;
    std::vector<float> rms;
    for (const auto& row : baseline)
      if (!sensor_fault(row.data())) {
        live.push_back(&row);
        rms.push_back(row[0]);
      }
    const float ref = rms.empty() ? 0.0f : percentile(rms, 0.9f);
    std::vector<const std::vector<float>*> usable;
    for (const auto* row : live)
      if ((*row)[0] >= idle_ratio * ref) usable.push_back(row);
    if (usable.size() < 10) return false;
    for (std::size_t f = 0; f < kNumFeatures; ++f) {
      std::vector<float> col;
      for (const auto* row : usable) col.push_back((*row)[f]);
      median_[f] = median(col);
      for (auto& v : col) v = std::fabs(v - median_[f]);
      const float mad = median(col) * 1.4826f;
      scale_[f] = std::max(mad, 0.05f * std::fabs(median_[f]) + 1e-9f);
    }
    trained_ = true;
    return true;
  }

  // Returns the score; sets driver to the index of the feature with the largest deviation.
  float score(const Features x, int* driver) const {
    float best = -1;
    for (std::size_t f = 0; f < kNumFeatures; ++f) {
      const float z = std::fabs(x[f] - median_[f]) / scale_[f];
      if (z > best) {
        best = z;
        *driver = static_cast<int>(f);
      }
    }
    return best;
  }

  // True when the signal is flatter than any working sensor: no data, not a quiet machine.
  // Needs no baseline, so it also guards the learning phase.
  bool sensor_fault(const float* x) const { return x[0] < flat_rms; }

  // True when overall vibration is so far below baseline the machine is likely off.
  bool idle(const Features x) const { return x[0] < idle_ratio * median_[0]; }

  // Updates the alarm state; returns true while alarming. An alarm is raised after
  // `consecutive` windows above threshold and then held until `consecutive` windows in a
  // row score below clear_threshold, so a fault near the threshold doesn't flap.
  // A sensor-fault or idle window never alarms and clears everything (no data and a stop
  // are not faults; a fault still there on restart re-alarms).
  bool update(const Features x, float* score_out, int* driver) {
    if (sensor_fault(x) || idle(x)) {
      reset_streak();
      *score_out = 0.0f;
      *driver = 0;
      return false;
    }
    const float s = score(x, driver);
    *score_out = s;
    streak_ = s > threshold ? streak_ + 1 : 0;
    if (!alarm_) {
      if (streak_ >= consecutive) {
        alarm_ = true;
        clear_streak_ = 0;
      }
    } else {
      clear_streak_ = s < clear_threshold ? clear_streak_ + 1 : 0;
      if (clear_streak_ >= consecutive) reset_streak();
    }
    return alarm_;
  }

  // Forgets any run of high windows and clears a latched alarm.
  void reset_streak() {
    streak_ = 0;
    clear_streak_ = 0;
    alarm_ = false;
  }

  const float* medians() const { return median_; }
  const float* scales() const { return scale_; }
  void load(const float* med, const float* scl) {
    std::copy(med, med + kNumFeatures, median_);
    std::copy(scl, scl + kNumFeatures, scale_);
    trained_ = true;
  }

 private:
  static float median(std::vector<float> v) {
    std::sort(v.begin(), v.end());
    const std::size_t n = v.size();
    return n % 2 ? v[n / 2] : 0.5f * (v[n / 2 - 1] + v[n / 2]);
  }
  // Linear interpolation between closest ranks, as numpy.percentile does by default.
  static float percentile(std::vector<float> v, float q) {
    std::sort(v.begin(), v.end());
    const float pos = q * static_cast<float>(v.size() - 1);
    const std::size_t lo = static_cast<std::size_t>(pos);
    const std::size_t hi = std::min(lo + 1, v.size() - 1);
    return v[lo] + (pos - static_cast<float>(lo)) * (v[hi] - v[lo]);
  }
  float median_[kNumFeatures] = {};
  float scale_[kNumFeatures] = {};
  bool trained_ = false;
  bool alarm_ = false;
  int streak_ = 0;
  int clear_streak_ = 0;
};

}  // namespace vibemon
