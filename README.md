# edge-predictive-maintenance

**A £10 sensor that learns what a healthy motor sounds like, and tells you when it starts to change.**

Unplanned downtime usually starts as a change in vibration weeks before anything breaks. Vibration monitoring is normally an expensive, specialist install. This project does the core of it on an ESP32 with an MPU6050 accelerometer: sample at 1 kHz, compute vibration features on the device, learn a baseline from the machine running normally, and publish an alarm over MQTT, with a hint at the likely cause, when it departs from that baseline for long enough.

> **Status:** MVP. The detection algorithm works on simulated faults, the ESP32's C++ maths is checked against the Python reference in CI, and the full sketch builds for the ESP32 in CI. It hasn't been flashed to a board or bolted to a real machine yet. That's the next step. See [PRD](docs/PRD.md).

## How it works

```
MPU6050 ──I²C 1 kHz──► ESP32: 1024-sample window
                          ├─ features: RMS, crest factor, kurtosis, energy in 4 frequency bands
                          ├─ first ~60 windows: learn baseline (median, MAD), save to flash
                          └─ after that: robust z-score per feature → alarm after 3 windows in a row
                                     (machine stopped? state "idle", never an alarm)
                                     │
                                     └──MQTT──► vibemon/motor1 {state, features, score, driver}
```

`state` is `learning`, `ok`, `alarm` or `idle`. Idle means overall vibration has dropped below 20% of the baseline RMS, which almost always means the machine has been switched off. Idle windows aren't scored and reset the alarm count, so a planned stop doesn't page anyone.

No labelled fault data is needed. The detector only learns "normal" and flags sustained departures. The feature that moved most gives a first hint at the cause:

| Feature that moved | Likely cause to check |
|---|---|
| 10–40 Hz (1× running speed) | Imbalance |
| 40–90 Hz (2×–3×) | Misalignment, mounting |
| 90–250 Hz (higher harmonics) | Looseness, gearing |
| 250–500 Hz, kurtosis, crest | Early bearing wear, lubrication, impacts |

These are indicative hints, not a diagnosis. A vibration analyst still confirms.

## Try the detector without hardware

```bash
git clone https://github.com/harris-product/edge-predictive-maintenance
cd edge-predictive-maintenance
pip install -e ".[dev]"
pytest                          # 13 tests, including C++/Python parity (needs g++)
vibemon-demo --fault bearing    # also: imbalance, misalignment, looseness
```

`vibemon-demo` learns a baseline from a simulated 1,500 rpm motor, then introduces a fault gradually. On the simulator, every fault type is caught within a few windows of starting, attributed to the right frequency band, with no false alarms across 300 healthy windows.

## Hardware

| Part | Approx. cost |
|---|---|
| ESP32 dev board | £6 |
| MPU6050 breakout (GY-521) | £3 |
| Magnet or epoxy to mount on the motor housing | £2 |

Wiring: MPU6050 VCC → 3V3, GND → GND, SDA → GPIO21, SCL → GPIO22. Copy `firmware/include/secrets.example.h` to `secrets.h`, then `pio run -d firmware -t upload`. Hold BOOT at power-up to relearn the baseline (after maintenance, for example).

## Repo map

| Path | What's there |
|---|---|
| `firmware/include/features.h` | Features and detector in plain C++ (FFT included), runs on the ESP32 and on a laptop |
| `firmware/src/main.cpp` | ESP32 sketch: sampling, baseline in flash, MQTT |
| `src/vibemon/` | Python reference: features, detector, fault simulator, demo |
| `tests/test_firmware_parity.py` | Compiles the C++ with g++ and checks it against Python |
| `docs/` | PRD, decision log, deployment log |

## Licence

MIT
