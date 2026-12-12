# Deployment log

| Date | What I tried | What happened | What I changed |
|---|---|---|---|
| 2026-12 | Detector against simulated imbalance, misalignment, looseness and bearing faults | All four caught within a few windows and attributed to the right band; 0 false alarms in 300 healthy windows | Imbalance detection briefly dipped when the fault's phase cancelled the motor's own 1× component; the 3-window rule absorbed it |
| 2026-12 | Compiled the ESP32 maths on the host and compared with Python | Features match within 0.2%, scores within 2% (float32 vs float64) | Added the comparison to CI |
| 2026-12 | Tried to build the ESP32 sketch | Build sandbox couldn't download the ESP32 toolchain | Moved the firmware build to GitHub Actions, where it passes |
