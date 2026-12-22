"""Synthetic motor vibration with injectable faults.

Good enough to develop and test the detector before bolting a sensor to
anything. Real machines are messier; the deployment log records how the
detector does on the real thing.
"""

from __future__ import annotations

import numpy as np

from .features import FS_HZ, WINDOW

FAULTS = ("healthy", "imbalance", "misalignment", "bearing", "looseness")


class Machine:
    def __init__(self, run_hz: float = 25.0, seed: int = 0) -> None:
        self.run_hz = run_hz
        self.rng = np.random.default_rng(seed)
        self.t0 = 0.0

    def window(self, fault: str = "healthy", severity: float = 1.0,
               n: int = WINDOW, fs: float = FS_HZ) -> np.ndarray:
        if fault not in FAULTS:
            raise ValueError(f"fault must be one of {FAULTS}")
        t = self.t0 + np.arange(n) / fs
        self.t0 = t[-1] + 1 / fs
        f = self.run_hz * (1 + self.rng.normal(0, 0.002))  # slight speed wander
        r = self.rng
        x = (0.05 * np.sin(2 * np.pi * f * t + r.uniform(0, 6.3))
             + 0.015 * np.sin(2 * np.pi * 2 * f * t + r.uniform(0, 6.3))
             + 0.008 * np.sin(2 * np.pi * 3 * f * t + r.uniform(0, 6.3))
             + r.normal(0, 0.01, n))
        s = severity
        if fault == "imbalance":
            x += 0.10 * s * np.sin(2 * np.pi * f * t)
        elif fault == "misalignment":
            x += 0.06 * s * np.sin(2 * np.pi * 2 * f * t) + 0.03 * s * np.sin(2 * np.pi * 3 * f * t)
        elif fault == "looseness":
            for k in range(4, 10):
                x += 0.012 * s * np.sin(2 * np.pi * k * f * t + r.uniform(0, 6.3))
        elif fault == "bearing":
            # Outer-race defect: impacts at ~3.6x run speed, each ringing a ~350 Hz resonance.
            bpfo = 3.6 * f
            for t_hit in np.arange(r.uniform(0, 1 / bpfo), t[-1] - t[0], 1 / bpfo):
                k = int(t_hit * fs)
                tail = np.arange(n - k) / fs
                x[k:] += 0.2 * s * np.exp(-tail * 400) * np.sin(2 * np.pi * 350 * tail)
        return x + 1.0  # gravity on the z axis; features remove DC

    def stopped_window(self, n: int = WINDOW) -> np.ndarray:
        """Machine switched off: just the sensor's own noise floor and gravity."""
        return self.rng.normal(0, 0.004, n) + 1.0

    def dead_sensor_window(self, n: int = WINDOW, raw: int = -1) -> np.ndarray:
        """Sensor not answering: every read returns the same raw value.

        With the bus floating, Wire.read() gives -1, so the ESP32 sees raw -1
        (-1/8192 g at +/-4 g) on every sample. An MPU6050 that browned out and
        restarted asleep reads 0 instead; pass raw=0 for that.
        """
        return np.full(n, raw / 8192.0)
