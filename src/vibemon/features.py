"""Vibration features computed per window.

These are the same features the ESP32 computes on-device (firmware/include/features.h).
Keep the two in step: tests/test_firmware_parity.py compiles the C++ and compares.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

FS_HZ = 1000.0  # MPU6050 accelerometer max output rate
WINDOW = 1024
# Frequency bands (Hz). With a 25 Hz (1500 rpm) motor: 1x, 2x-3x, bearing/high-frequency.
BANDS: tuple[tuple[float, float], ...] = ((10, 40), (40, 90), (90, 250), (250, 500))
FEATURE_NAMES = ("rms", "crest", "kurtosis", "band_10_40", "band_40_90", "band_90_250",
                 "band_250_500")


@dataclass(frozen=True)
class Features:
    values: np.ndarray  # shape (len(FEATURE_NAMES),)

    def as_dict(self) -> dict[str, float]:
        return {n: float(v) for n, v in zip(FEATURE_NAMES, self.values, strict=True)}


def extract(window: np.ndarray, fs: float = FS_HZ) -> Features:
    """window: acceleration in g, any length; DC (gravity) is removed."""
    x = np.asarray(window, dtype=np.float64)
    x = x - x.mean()
    rms = float(np.sqrt(np.mean(x**2)))
    peak = float(np.max(np.abs(x)))
    crest = peak / rms if rms > 0 else 0.0
    m2 = np.mean(x**2)
    kurt = float(np.mean(x**4) / m2**2) if m2 > 0 else 0.0

    n = len(x)
    hann = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / n)
    spec = np.abs(np.fft.rfft(x * hann)) ** 2 / n
    freqs = np.arange(len(spec)) * fs / n
    bands = [float(spec[(freqs >= lo) & (freqs < hi)].sum()) for lo, hi in BANDS]
    return Features(np.array([rms, crest, kurt, *bands]))
