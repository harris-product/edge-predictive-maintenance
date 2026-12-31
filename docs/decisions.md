# Decision log

Newest first.

---

### 008 · Stopped-machine windows are kept out of the baseline
**Decision:** When learning, windows with RMS below `idle_ratio` (20%) of the 90th-percentile RMS of the learning windows are dropped, on top of the sensor-fault windows from 006. If fewer than 10 are left, the fit is refused and the ESP32 learns again from the next minute. `idle_ratio = 0` turns this off along with the idle state.
**Why:** The documented way to relearn is to hold BOOT at power-up after maintenance, and the machine often isn't running yet at that point. On the simulator, 29 stopped windows out of 60 inflated the band scales enough that a moderate looseness fault was never caught, and 35 or more made the off-state the baseline: healthy running then alarmed on 298 of 300 windows and a stop never read as idle. The reference is the 90th percentile rather than the median so it is still a running level when the machine was off for most of the minute, and one bump during learning can't move it. Limits: it needs roughly 10% of the windows to be running (fewer can't pass the 10-window minimum anyway), and a machine that is off for the whole minute is still learned as the baseline; telling that apart needs an absolute "running" level, which is for the bench test to establish.

### 007 · Alarms clear with hysteresis
**Decision:** An alarm is raised after 3 windows above the threshold (6) and then held until 3 windows in a row score below a lower `clear_threshold` (4.5). Idle and sensor-fault windows still clear everything. While an alarm is held through a dip, the hint stays with the feature that last scored clearly high.
**Why:** Before this, one window below threshold cleared the alarm and the next three re-raised it. On the simulator, a moderate misalignment (scores around the threshold) raised 20 separate alarms in 200 windows, and a full imbalance raised 18 because of single-window dips. Each one is a new MQTT `alarm` transition and, once something downstream notifies on it, a new page: exactly the alarm fatigue goal 4 is about. With hysteresis both are one alarm, and healthy runs still give 0 false alarms. The cost is that a fault that genuinely goes away clears 3 windows later than before, which doesn't matter for faults that develop over weeks. Clearing on a stop keeps 005's behaviour; it means at most one re-alarm per restart if the fault is still there. 4.5 is a first guess, like the other thresholds, for the bench test to check.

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
