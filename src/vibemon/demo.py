"""Run a simulated motor through a fault and watch the detector.

    vibemon-demo --fault bearing
"""

from __future__ import annotations

import argparse

from .detector import Detector
from .features import extract
from .synth import FAULTS, Machine


def run(fault: str, baseline_n: int = 30, healthy_n: int = 10, fault_n: int = 15,
        seed: int = 1) -> list[tuple[int, str, float, str, bool]]:
    m = Machine(seed=seed)
    det = Detector().fit([extract(m.window()) for _ in range(baseline_n)])
    rows = []
    for i in range(healthy_n + fault_n):
        phase = "healthy" if i < healthy_n else fault
        severity = 0.0 if i < healthy_n else min(1.0, (i - healthy_n + 1) / 5)
        v = det.update(extract(m.window(phase, severity)))
        rows.append((i, phase, v.score, v.driver, v.alarm, v.hint))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description="Simulated vibration anomaly detection")
    ap.add_argument("--fault", choices=FAULTS[1:], default="bearing")
    args = ap.parse_args()
    print(f"Learning baseline from 30 healthy windows, then injecting {args.fault} gradually\n")
    print(f"{'win':>3}  {'state':<12} {'score':>6}  {'driver':<13} alarm")
    for i, phase, score, driver, alarm, hint in run(args.fault):
        flag = f"ALARM  {hint}" if alarm else ""
        print(f"{i:>3}  {phase:<12} {score:>6.1f}  {driver:<13} {flag}")


if __name__ == "__main__":
    main()
