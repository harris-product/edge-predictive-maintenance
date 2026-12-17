"""Learn what healthy looks like, then flag sustained departures from it.

No labelled fault data needed: the detector learns a baseline from the
machine running normally (robust median / MAD per feature), scores each
new window by its largest deviation, and only alarms when that holds for
several windows in a row, so one bump doesn't page anyone.

A machine that has been switched off is not a fault. When overall vibration
drops well below the healthy baseline, the window is reported as idle and
never counts towards an alarm.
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


@dataclass
class Detector:
    threshold: float = 6.0  # robust z-score
    consecutive: int = 3  # windows above threshold before alarming
    idle_ratio: float = 0.2  # RMS below this fraction of baseline RMS = machine stopped
    median: np.ndarray | None = None
    scale: np.ndarray | None = None
    _streak: int = field(default=0, init=False)

    @property
    def trained(self) -> bool:
        return self.median is not None

    def fit(self, baseline: list[Features]) -> Detector:
        if len(baseline) < 10:
            raise ValueError("Need at least 10 healthy windows to learn a baseline")
        X = np.stack([f.values for f in baseline])
        self.median = np.median(X, axis=0)
        mad = np.median(np.abs(X - self.median), axis=0) * 1.4826
        # Floor the scale so a very quiet feature doesn't make tiny changes look huge.
        self.scale = np.maximum(mad, 0.05 * np.abs(self.median) + 1e-9)
        return self

    def score(self, f: Features) -> tuple[float, str]:
        z = np.abs(f.values - self.median) / self.scale
        i = int(np.argmax(z))
        return float(z[i]), FEATURE_NAMES[i]

    def is_idle(self, f: Features) -> bool:
        """True when overall vibration is so far below baseline the machine is likely off."""
        return bool(f.values[0] < self.idle_ratio * self.median[0])

    def update(self, f: Features) -> Verdict:
        if not self.trained:
            raise RuntimeError("Detector has no baseline yet")
        if self.is_idle(f):
            # A stop is not a fault, and it breaks any run of high windows.
            self._streak = 0
            return Verdict(0.0, "rms", False, None, idle=True)
        s, driver = self.score(f)
        self._streak = self._streak + 1 if s > self.threshold else 0
        alarm = self._streak >= self.consecutive
        return Verdict(round(s, 2), driver, alarm, HINTS.get(driver) if alarm else None)
