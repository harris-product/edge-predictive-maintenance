import numpy as np
import pytest

from vibemon.demo import run
from vibemon.detector import HINTS, Detector
from vibemon.features import Features, extract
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


@pytest.mark.parametrize("raw", [-1, 0])  # bus floating / sensor reset asleep
def test_dead_sensor_is_sensor_fault_not_idle(raw):
    m, det = trained()
    dead = extract(m.dead_sensor_window(raw=raw))
    # Without the check, a flat-lined sensor reads exactly like a stopped machine.
    assert det.is_idle(dead)
    verdicts = [det.update(dead) for _ in range(10)]
    assert all(v.sensor_fault and not v.idle and not v.alarm for v in verdicts)
    # A working sensor on a stopped machine is still idle, not a fault.
    v = det.update(extract(m.stopped_window()))
    assert v.idle and not v.sensor_fault


def test_sensor_fault_resets_alarm_streak():
    m, det = trained()
    for _ in range(det.consecutive - 1):
        assert not det.update(extract(m.window("bearing", 1.0))).alarm
    assert det.update(extract(m.dead_sensor_window())).sensor_fault
    assert not det.update(extract(m.window("bearing", 1.0))).alarm


def test_baseline_ignores_dead_sensor_windows():
    m = Machine(seed=2)
    healthy = [extract(m.window()) for _ in range(30)]
    clean = Detector().fit(healthy)
    # A sensor that dropped out for a third of the learning phase.
    mixed = healthy[:10] + [extract(m.dead_sensor_window())] * 15 + healthy[10:]
    det = Detector().fit(mixed)
    np.testing.assert_allclose(det.median, clean.median)
    np.testing.assert_allclose(det.scale, clean.scale)


def test_baseline_of_mostly_dead_sensor_is_refused():
    m = Machine()
    windows = [extract(m.window()) for _ in range(5)]
    windows += [extract(m.dead_sensor_window()) for _ in range(55)]
    with pytest.raises(ValueError, match="55 dropped as sensor faults"):
        Detector().fit(windows)


@pytest.mark.parametrize("stopped", [10, 35, 45])
def test_baseline_ignores_stopped_machine_windows(stopped):
    # Relearn after maintenance, machine started partway through the learning minute.
    # Before this, 30+ stopped windows out of 60 made the off-state the baseline and
    # healthy running alarmed on almost every window.
    m = Machine(seed=1)
    running = [extract(m.window()) for _ in range(60 - stopped)]
    clean = Detector().fit(running)
    det = Detector().fit([extract(m.stopped_window()) for _ in range(stopped)] + running)
    np.testing.assert_allclose(det.median, clean.median)
    np.testing.assert_allclose(det.scale, clean.scale)
    assert not any(det.update(extract(m.window())).alarm for _ in range(100))
    assert det.update(extract(m.stopped_window())).idle


def test_baseline_of_mostly_stopped_machine_is_refused():
    m = Machine()
    windows = [extract(m.stopped_window()) for _ in range(52)]
    windows += [extract(m.window()) for _ in range(8)]
    with pytest.raises(ValueError, match="got 8 \(52 dropped as machine stopped\)"):
        Detector().fit(windows)


def test_stopped_windows_kept_in_baseline_when_idle_disabled():
    m = Machine()
    windows = [extract(m.stopped_window()) for _ in range(20)]
    windows += [extract(m.window()) for _ in range(20)]
    det = Detector(idle_ratio=0.0).fit(windows)
    assert det.median[0] < Detector().fit(windows).median[0]


def _at(det, z, feature=0):
    """A window scoring exactly z on one feature and 0 on the rest."""
    v = det.median.copy()
    v[feature] += z * det.scale[feature]
    return Features(v)


def test_alarm_holds_until_score_stays_below_clear_threshold():
    m, det = trained()
    band = 3  # band_10_40: above baseline RMS, so never idle
    for _ in range(det.consecutive):
        v = det.update(_at(det, 10, band))
    assert v.alarm
    # Between clear and alarm thresholds: not enough to raise an alarm, but it holds one.
    for _ in range(10):
        assert det.update(_at(det, 5, band)).alarm
    # A healthy window or two isn't enough; `consecutive` of them in a row is.
    assert det.update(_at(det, 1, band)).alarm
    assert det.update(_at(det, 5, band)).alarm  # breaks the clear run
    for _ in range(det.consecutive - 1):
        assert det.update(_at(det, 1, band)).alarm
    assert not det.update(_at(det, 1, band)).alarm
    # Once cleared, it takes a full run above threshold to alarm again.
    for _ in range(det.consecutive - 1):
        assert not det.update(_at(det, 10, band)).alarm
    assert det.update(_at(det, 10, band)).alarm


def test_fault_near_threshold_raises_one_alarm_not_many():
    # Moderate misalignment scores around the threshold. Before hysteresis this raised
    # 20 separate alarms in 200 windows; it should be one alarm that stays up.
    m = Machine(seed=4)
    det = Detector().fit([extract(m.window()) for _ in range(30)])
    alarms = [det.update(extract(m.window("misalignment", 0.4))).alarm for _ in range(200)]
    pairs = zip([False, *alarms[:-1]], alarms, strict=True)
    raises = sum(1 for prev, cur in pairs if cur and not prev)
    assert raises == 1
    assert alarms[-1]


def test_hint_stays_with_what_raised_the_alarm():
    m, det = trained()
    for _ in range(det.consecutive):
        v = det.update(extract(m.window("bearing", 1.0)))
    assert v.alarm and "bearing" in v.hint
    # A near-normal window keeps the alarm and its hint, whatever its own largest feature is.
    v = det.update(extract(m.window()))
    assert v.alarm and v.hint == HINTS["band_250_500"]


def test_stop_clears_a_latched_alarm():
    m, det = trained()
    for _ in range(det.consecutive):
        v = det.update(extract(m.window("bearing", 1.0)))
    assert v.alarm and det.alarming
    assert det.update(extract(m.stopped_window())).idle
    assert not det.alarming
    assert not det.update(extract(m.window())).alarm


def test_clear_threshold_above_threshold_is_refused():
    with pytest.raises(ValueError, match="could never clear"):
        Detector(threshold=6.0, clear_threshold=7.0)
