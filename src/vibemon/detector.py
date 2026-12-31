"""Learn what healthy looks like, then flag sustained departures from it.

No labelled fault data needed: the detector learns a baseline from the
machine running normally (robust median / MAD per feature), scores each
new window by its largest deviation, and only alarms when that holds for
several windows in a row, so one bump doesn't page anyone. Once raised, an
alarm holds until the score has stayed below a lower clear threshold for the
same number of windows, so a fault hovering near the threshold, or one that
dips for a window, doesn't flap between alarm and ok and page people again
every time it comes back.

A machine that has been switched off is not a fault. When overall vibration
drops well below the healthy baseline, the window is reported as idle and
never counts towards an alarm.

A sensor that has come loose, lost power or stopped answering on I2C returns
the same value every sample. That isn't a quiet machine, it's no data, so a
window flatter than the sensor's own noise floor is reported as a sensor
fault. Those windows are also kept out of the baseline.

The machine may also be stopped for part of the learning phase (after a relearn
at the end of maintenance, before it's started up). Those windows are dropped
from the baseline too, judged against the loud end of what was recorded, so a
baseline is never learned from the off-state.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .features import FEATURE_NAMES, Features

# Which feature moving first points at which likely cause. Indicative only.
HINTS = {
    "band_10_40": "1x running speed up: check for imbalance",
    "band_40_90": "2x-3x running speed up: check alignment and mounting",
    "band_90_250": "mid-frequency energy up: check looseness or gearing",
    "band_250_500": "high-frequency energy up: early bearing wear or lubrication",
    "kurtosis": "impulsive signal: possible bearing defect or impacts",
    "crest": "spiky signal: possible impacts or early bearing defect",
    "rms": "overall vibration up",
}


@dataclass
class Verdict:
    score: float
    driver: str
    alarm: bool
    hint: str | None
    idle: bool = False
    sensor_fault: bool = False


@dataclass
class Detector:
    threshold: float = 6.0  # robust z-score
    consecutive: int = 3  # windows above threshold before alarming, and below clear to clear
    clear_threshold: float = 4.5  # an alarm clears only once the score stays below this
    idle_ratio: float = 0.2  # RMS below this fraction of baseline RMS = machine stopped
    # RMS (g) below this = flat-lined sensor. The MPU6050's own noise floor is ~4 mg RMS,
    # so a working sensor on a stopped machine stays well above it.
    flat_rms: float = 5e-4
    median: np.ndarray | None = None
    scale: np.ndarray | None = None
    _streak: int = field(default=0, init=False)
    _clear_streak: int = field(default=0, init=False)
    _alarm_driver: str | None = field(default=None, init=False)  # set while an alarm is latched

    def __post_init__(self) -> None:
        if self.clear_threshold > self.threshold:
            raise ValueError(
                f"clear_threshold ({self.clear_threshold}) must not be above "
                f"threshold ({self.threshold}), or an alarm could never clear"
            )

    @property
    def alarming(self) -> bool:
        return self._alarm_driver is not None

    def reset(self) -> None:
        """Forget any run of high windows and clear a latched alarm."""
        self._streak = 0
        self._clear_streak = 0
        self._alarm_driver = None

    @property
    def trained(self) -> bool:
        return self.median is not None

    def fit(self, baseline: list[Features]) -> Detector:
        live = [f for f in baseline if not self.is_sensor_fault(f)]
        # Drop windows where the machine was stopped. The reference is the 90th percentile
        # RMS, not the median, so it is still a running level when the machine was off for
        # most of the learning phase; one bump during learning can't move it.
        ref = np.percentile([f.values[0] for f in live], 90) if live else 0.0
        usable = [f for f in live if f.values[0] >= self.idle_ratio * ref]
        if len(usable) < 10:
            faults, stopped = len(baseline) - len(live), len(live) - len(usable)
            parts = [f"{faults} dropped as sensor faults"] if faults else []
            parts += [f"{stopped} dropped as machine stopped"] if stopped else []
            extra = f" ({', '.join(parts)})" if parts else ""
            raise ValueError(
                f"Need at least 10 healthy windows to learn a baseline, got {len(usable)}{extra}"
            )
        X = np.stack([f.values for f in usable])
        self.median = np.median(X, axis=0)
        mad = np.median(np.abs(X - self.median), axis=0) * 1.4826
        # Floor the scale so a very quiet feature doesn't make tiny changes look huge.
        self.scale = np.maximum(mad, 0.05 * np.abs(self.median) + 1e-9)
        return self

    def score(self, f: Features) -> tuple[float, str]:
        z = np.abs(f.values - self.median) / self.scale
        i = int(np.argmax(z))
        return float(z[i]), FEATURE_NAMES[i]

    def is_sensor_fault(self, f: Features) -> bool:
        """True when the signal is flatter than any working sensor: no data, not a quiet machine."""
        return bool(f.values[0] < self.flat_rms)

    def is_idle(self, f: Features) -> bool:
        """True when overall vibration is so far below baseline the machine is likely off."""
        return bool(f.values[0] < self.idle_ratio * self.median[0])

    def update(self, f: Features) -> Verdict:
        if not self.trained:
            raise RuntimeError("Detector has no baseline yet")
        if self.is_sensor_fault(f):
            # No data says nothing about the machine; don't let it count either way.
            self.reset()
            return Verdict(0.0, "rms", False, None, sensor_fault=True)
        if self.is_idle(f):
            # A stop is not a fault: it breaks any run of high windows and clears an alarm.
            # If the fault is still there on restart, it re-alarms after `consecutive` windows.
            self.reset()
            return Verdict(0.0, "rms", False, None, idle=True)
        s, driver = self.score(f)
        self._streak = self._streak + 1 if s > self.threshold else 0
        if not self.alarming:
            if self._streak >= self.consecutive:
                self._alarm_driver = driver
                self._clear_streak = 0
        else:
            self._clear_streak = self._clear_streak + 1 if s < self.clear_threshold else 0
            if self._clear_streak >= self.consecutive:
                self.reset()
            elif s > self.threshold:
                self._alarm_driver = driver  # hint follows the latest clearly-high window
        # While latched through a dip, the hint stays with what raised the alarm,
        # not whichever feature happens to be largest in a near-normal window.
        hint = HINTS.get(self._alarm_driver) if self.alarming else None
        return Verdict(round(s, 2), driver, self.alarming, hint)
