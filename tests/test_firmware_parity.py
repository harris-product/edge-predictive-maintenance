"""The ESP32's C++ must agree with the Python reference.

Compiles firmware/include/features.h on the host with g++ and feeds both
implementations the same simulated windows.
"""

import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from vibemon.detector import Detector
from vibemon.features import FEATURE_NAMES, extract
from vibemon.synth import Machine

ROOT = Path(__file__).parent.parent
SRC = ROOT / "firmware" / "test_host" / "features_test.cpp"

pytestmark = pytest.mark.skipif(shutil.which("g++") is None, reason="needs g++")


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    out = tmp_path_factory.mktemp("fw") / "features_test"
    subprocess.run(["g++", "-std=c++17", "-O2", str(SRC), "-o", str(out)], check=True)
    return out


def test_features_and_scores_match_python(binary):
    m = Machine(seed=7)
    baseline = [m.window().astype(np.float32) for _ in range(20)]
    # A dropout during learning: both sides must leave it out of the baseline.
    baseline[5] = m.dead_sensor_window().astype(np.float32)
    # Machine not started yet for the first windows of learning: both sides drop them too.
    baseline = [m.stopped_window().astype(np.float32) for _ in range(12)] + baseline
    # Run through Detector.update() in order on both sides: raise an alarm, hold it through
    # a healthy dip, clear it after enough healthy windows, then the other fault types.
    seq = (["healthy"] + ["bearing"] * 3 + ["healthy", "bearing"] + ["healthy"] * 3
           + ["imbalance", "misalignment", "looseness"])
    expected_alarm = [0, 0, 0, 1, 1, 1, 1, 1, 0]
    tests = [m.window(f, 1.0).astype(np.float32) for f in seq]
    tests.append(m.stopped_window().astype(np.float32))
    tests.append(m.dead_sensor_window().astype(np.float32))
    lines = [f"{len(baseline)} {len(baseline[0])}"]
    lines += [" ".join(f"{v:.7g}" for v in w) for w in baseline + tests]
    res = subprocess.run([str(binary)], input="\n".join(lines), capture_output=True,
                         text=True, check=True)
    rows = [list(map(float, r.split())) for r in res.stdout.strip().splitlines()]

    py_base = [extract(w) for w in baseline]
    det = Detector().fit(py_base)
    for w, row in zip(baseline + tests, rows, strict=True):
        f = extract(w)
        np.testing.assert_allclose(row[:7], f.values, rtol=2e-3, atol=1e-7,
                                   err_msg=str(FEATURE_NAMES))
    py_alarm = []
    for w, row in zip(tests, rows[len(baseline):], strict=True):
        score, driver = det.score(extract(w))
        assert row[7] == pytest.approx(score, rel=2e-2)
        assert FEATURE_NAMES[int(row[8])] == driver
        assert bool(row[9]) == det.is_idle(extract(w))
        assert bool(row[10]) == det.is_sensor_fault(extract(w))
        py_alarm.append(det.update(extract(w)).alarm)
    cpp_alarm = [bool(r[11]) for r in rows[len(baseline):]]
    assert cpp_alarm == py_alarm
    assert cpp_alarm[: len(expected_alarm)] == [bool(a) for a in expected_alarm]
    assert rows[-2][9] == 1, "stopped window should be idle in C++ too"
    assert rows[-2][10] == 0, "stopped window is not a sensor fault"
    assert rows[-1][10] == 1, "flat-lined window should be a sensor fault in C++ too"
