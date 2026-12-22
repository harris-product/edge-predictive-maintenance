# Deployment log

| Date | What I tried | What happened | What I changed |
|---|---|---|---|
| 2026-12 | Detector against simulated imbalance, misalignment, looseness and bearing faults | All four caught within a few windows and attributed to the right band; 0 false alarms in 300 healthy windows | Imbalance detection briefly dipped when the fault's phase cancelled the motor's own 1× component; the 3-window rule absorbed it |
| 2026-12 | Compiled the ESP32 maths on the host and compared with Python | Features match within 0.2%, scores within 2% (float32 vs float64) | Added the comparison to CI |
| 2026-12 | Tried to build the ESP32 sketch | Build sandbox couldn't download the ESP32 toolchain | Moved the firmware build to GitHub Actions, where it passes |
| 2026-12 | Fed the detector simulated windows from a switched-off machine (sensor noise only) | Every one scored well over threshold and alarmed as "overall vibration up" | Added an idle state below 20% of baseline RMS, in both Python and C++; parity test covers it |
| 2026-12 | Fed the detector simulated windows from a dead sensor (every sample the same raw value, as when the I²C bus floats or the MPU6050 resets asleep) | Read as `idle`, indistinguishable from a switched-off machine; a dropout during learning would also have gone into the baseline | Added a `sensor_fault` state for flat-lined windows and failed I²C reads, kept them out of the baseline, in both Python and C++; parity test covers it |
