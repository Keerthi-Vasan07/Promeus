import numpy as np
import pytest

from backend.config import get_settings
from backend.edge.features import FEATURE_NAMES
from backend.edge.pipeline import infer_operating_condition, load_pipeline
from backend.edge.simulator import WINDOW, MotorSimulator


@pytest.fixture(scope="module")
def pipe():
    return load_pipeline(get_settings().edge_model_path)


def _rate(pipe, phase, fault=None, n=60, seed=3):
    sim, hits, conds = MotorSimulator(seed), 0, set()
    for _ in range(n):
        w = sim.window(phase, fault)
        r = pipe.process(w.samples, w.rpm, w.rpm_trend, w.current_a, w.temperature_c, w.load_pct)
        hits += r.prediction.label == "anomaly"
        conds.add(r.operating_condition)
    return hits / n, conds


def test_window_shape_and_determinism():
    a, b = MotorSimulator(1).window("steady"), MotorSimulator(1).window("steady")
    assert a.samples.shape == (WINDOW,) and np.allclose(a.samples, b.samples)


@pytest.mark.parametrize("phase,cond", [("steady", "steady_state"), ("high_load", "high_load"), ("startup", "motor_startup"), ("shutdown", "motor_shutdown")])
def test_operating_condition_is_inferred_from_telemetry(pipe, phase, cond):
    _, conds = _rate(pipe, phase, n=20)
    assert conds == {cond}


def test_normal_operation_is_not_flagged(pipe):
    assert _rate(pipe, "steady")[0] <= 0.05 and _rate(pipe, "high_load")[0] <= 0.05


@pytest.mark.parametrize("fault", ["bearing", "imbalance", "looseness", "overheating"])
def test_faults_are_flagged(pipe, fault):
    assert _rate(pipe, "steady", fault)[0] >= 0.9


def test_unseen_startup_transient_is_mostly_flagged_as_anomaly(pipe):
    """Premise of PROMEUS: the frozen model has never seen startup transients and flags them."""
    assert _rate(pipe, "startup")[0] >= 0.8


def test_model_is_int8_and_reports_static_stats(pipe):
    for i in (1, 2, 3):
        assert pipe.model.p[f"W{i}"].dtype == np.int8
    st = pipe.model.static_stats()
    assert st["estimated_flash_bytes"] < 100 * 1024 and "NOT a measurement" in st["note"]


def test_wrong_window_length_rejected(pipe):
    with pytest.raises(ValueError):
        pipe.process([0.0] * 10, 1480, 0, 5, 50, 50)


def test_device_label_is_authoritative_and_host_reference_kept(pipe):
    w = MotorSimulator(2).window("steady")
    r = pipe.process(w.samples, w.rpm, 0, w.current_a, w.temperature_c, w.load_pct, device_label="anomaly", device_score=0.8)
    assert r.inference_source == "device" and r.prediction.label == "anomaly" and "host_reference" in r.extras


def test_benchmark_is_labelled_host_measurement(pipe):
    b = pipe.benchmark(30)
    assert b["latency_ms_mean"] > 0 and "host CPU" in b["measured_on"] and "not measured" in b["target_status"]["avg_power_mw"]


def test_feature_vector_names():
    assert len(FEATURE_NAMES) == 12 and infer_operating_condition(700, 300, 40) == "motor_startup"
