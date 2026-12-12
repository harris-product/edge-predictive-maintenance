# Decision log

Newest first.

---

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
