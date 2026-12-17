import numpy as np
import pytest

from vibemon.demo import run
from vibemon.detector import Detector
from vibemon.features import extract
from vibemon.synth import Machine


def trained(seed=0, n=30):
    m = Machine(seed=seed)
    return m, Detector().fit([extract(m.window()) for _ in range(n)])


def test_features_shape_and_dc_removed():
    m = Machine()
    f = extract(m.window()).as_dict()
    assert len(f) == 7
    assert 0.02 < f["rms"] < 0.1  # gravity's 1 g removed
    assert 1.4 < f["kurtosis"] < 3.5  # sinusoid (1.5) plus noise (3.0)


def test_dominant_band_follows_frequency():
    t = np.arange(1024) / 1000
    f = extract(np.sin(2 * np.pi * 300 * t)).as_dict()
    assert max(("band_10_40", "band_40_90", "band_90_250", "band_250_500"),
               key=f.get) == "band_250_500"


def test_no_false_alarms_on_healthy_machine():
    m, det = trained(seed=3)
    alarms = sum(det.update(extract(m.window())).alarm for _ in range(300))
    assert alarms == 0


@pytest.mark.parametrize(
    "fault,driver",
    [("imbalance", "band_10_40"), ("misalignment", "band_40_90"),
     ("looseness", "band_90_250"), ("bearing", "band_250_500")],
)
def test_each_fault_detected_and_attributed(fault, driver):
    rows = run(fault, seed=5)
    alarms = [r for r in rows if r[4]]
    assert alarms, f"{fault} never alarmed"
    assert all(r[1] == fault for r in alarms), "alarmed during healthy phase"
    assert alarms[0][0] - 10 <= 8, "too slow to detect"
    assert alarms[-1][3] == driver


def test_single_spike_does_not_alarm():
    m, det = trained()
    v = det.update(extract(m.window("bearing", 1.0)))
    assert v.score > det.threshold and not v.alarm
    for _ in range(5):
        assert not det.update(extract(m.window())).alarm


def test_needs_baseline():
    with pytest.raises(ValueError):
        Detector().fit([])
    with pytest.raises(RuntimeError):
        Detector().update(extract(Machine().window()))


def test_stopped_machine_is_idle_not_alarm():
    m, det = trained()
    stopped = extract(m.stopped_window())
    # Without the idle check this window would score far over threshold.
    assert det.score(stopped)[0] > det.threshold
    verdicts = [det.update(extract(m.stopped_window())) for _ in range(20)]
    assert all(v.idle and not v.alarm and v.hint is None for v in verdicts)
    # Starting back up is healthy again, not idle.
    v = det.update(extract(m.window()))
    assert not v.idle and not v.alarm


def test_stop_resets_alarm_streak():
    m, det = trained()
    for _ in range(det.consecutive - 1):
        assert not det.update(extract(m.window("bearing", 1.0))).alarm
    assert det.update(extract(m.stopped_window())).idle
    for _ in range(det.consecutive - 1):
        assert not det.update(extract(m.window("bearing", 1.0))).alarm
    assert det.update(extract(m.window("bearing", 1.0))).alarm


def test_idle_can_be_disabled():
    m, det = trained()
    det.idle_ratio = 0.0
    verdicts = [det.update(extract(m.stopped_window())) for _ in range(det.consecutive)]
    assert not any(v.idle for v in verdicts)
    assert verdicts[-1].alarm
