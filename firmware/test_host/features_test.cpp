// Host-side harness for features.h, driven by tests/test_firmware_parity.py.
//
// stdin:  first line "B N" = number of baseline windows and window length,
//         then B baseline windows, then any number of test windows,
//         one window per line as space-separated floats.
// stdout: one line per window: 7 features, then for test windows the score, driver index,
//         idle flag, sensor-fault flag and alarm flag. Test windows go through
//         Detector::update() in order, so the alarm flag reflects the whole sequence.
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "../include/features.h"

int main() {
  std::size_t nb = 0, n = 0;
  std::cin >> nb >> n;
  std::string line;
  std::getline(std::cin, line);

  vibemon::Detector det;
  std::vector<std::vector<float>> baseline;
  std::size_t idx = 0;
  while (std::getline(std::cin, line)) {
    if (line.empty()) continue;
    std::istringstream ss(line);
    std::vector<float> x;
    float v;
    while (ss >> v) x.push_back(v);
    vibemon::Features f;
    vibemon::extract(x.data(), x.size(), vibemon::kFsHz, f);
    for (std::size_t i = 0; i < vibemon::kNumFeatures; ++i) std::cout << f[i] << ' ';
    if (idx < nb) {
      baseline.emplace_back(f, f + vibemon::kNumFeatures);
      if (baseline.size() == nb && !det.fit(baseline)) {
        std::cerr << "fit failed: fewer than 10 usable baseline windows\n";
        return 1;
      }
    } else {
      int driver = -1;
      std::cout << det.score(f, &driver) << ' ' << driver << ' ' << det.idle(f) << ' '
                << det.sensor_fault(f) << ' ';
      float s = 0;
      int d = 0;
      std::cout << det.update(f, &s, &d);
    }
    std::cout << '\n';
    ++idx;
  }
  return 0;
}
