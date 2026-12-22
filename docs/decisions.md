# Decision log

Newest first.

---

### 006 · A flat-lined sensor is a "sensor_fault", not idle
**Decision:** A window with RMS below 0.5 mg (`flat_rms`), or with more than 1% failed I²C reads on the device, is reported as `sensor_fault`: not scored, never learned from, and it resets the alarm streak. The ESP32 rewrites the MPU6050's config registers after each one.
**Why:** After 005, a disconnected or browned-out sensor (constant reading, RMS exactly 0) read as `idle` indefinitely, so a dead sensor looked like a machine that was switched off, and a dropout during learning would have dragged the baseline down. The MPU6050's own noise floor is about 4 mg RMS, so a working sensor on a stopped machine sits roughly ten times above the threshold; anything below it is no data, not a quiet machine. A few failed reads are tolerated (the sample repeats the last good one) so I²C glitches from plant-floor noise don't throw away whole windows. Like the idle ratio, both numbers should be checked on the bench.

### 005 · A stopped machine is "idle", not an alarm
**Decision:** If a window's RMS is below 20% of the baseline RMS, report `idle`, skip scoring and reset the alarm streak. The ratio is configurable (`idle_ratio`; 0 turns it off).
**Why:** Most machines stop for shifts, weekends and maintenance. Without this, every stop scored far above threshold and alarmed with "overall vibration up", which is both wrong and exactly the alarm fatigue goal 4 is about. The trade-off: a fault that makes vibration collapse (a seized or decoupled shaft) reads as idle. That's a job for a run-status signal from the PLC or motor current, not for this detector. 20% is a first guess from the simulator; the bench test should check it against a real fan's off-state noise floor.

### 004 · One C++ header, tested on the host
**Decision:** All the maths lives in `features.h` with no Arduino dependencies, compiled with g++ in CI and compared with Python.
**Why:** Debugging FFT maths on a microcontroller over serial is slow and painful. If the host build matches the reference to 0.2%, the device will too.

### 003 · Alarm only after 3 consecutive windows
**Decision:** A single high window never alarms.
**Why:** Doors slam and forklifts pass. Maintenance teams switch off systems that cry wolf. Three seconds of sustained change costs nothing in detection time for faults that develop over weeks.

### 002 · Robust statistics (median and MAD), not mean and standard deviation
**Decision:** The baseline uses median and median absolute deviation, with a floor on the scale.
**Why:** A few odd windows during baseline learning (someone bumps the machine) would inflate a standard deviation and blind the detector. Median and MAD ignore them.

### 001 · Unsupervised "learn normal" instead of a fault classifier
**Decision:** Learn each machine's own baseline and flag departures.
**Why:** Nobody has labelled failure data for the long tail of machines, and every machine is different. "This one has changed" is useful on day one; "this is bearing wear" needs data that doesn't exist yet.
