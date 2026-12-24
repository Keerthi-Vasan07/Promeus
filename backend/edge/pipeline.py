"""Edge pipeline: sensors -> preprocessing -> features -> INT8 model -> prediction -> operating condition."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from backend.edge.features import extract_features, to_vector
from backend.edge.model import EdgePrediction, Int8EdgeModel
from backend.edge.preprocessing import preprocess
from backend.edge.simulator import RATED_RPM, WINDOW


def infer_operating_condition(rpm: float, rpm_trend: float, load_pct: float) -> str:
    """Operating condition inferred from telemetry only (never from simulator ground truth)."""
    if rpm_trend > 50 and rpm < 0.9 * RATED_RPM:
        return "motor_startup"
    if rpm_trend < -50 and rpm < 0.9 * RATED_RPM:
        return "motor_shutdown"
    if rpm >= 0.9 * RATED_RPM:
        return "high_load" if load_pct >= 80 else "steady_state"
    return "unknown"


@dataclass
class EdgeResult:
    features: dict
    vector: np.ndarray
    prediction: EdgePrediction
    operating_condition: str
    latency_ms: float
    inference_source: str = "host_int8_sim"
    extras: dict = field(default_factory=dict)


class EdgePipeline:
    """Interface designed for later MCU integration: `process` accepts a raw window and scalar telemetry
    and, optionally, the label already computed on the device (ESP32/STM32)."""

    def __init__(self, model: Int8EdgeModel):
        self.model = model

    def process(self, samples, rpm: float, rpm_trend: float, current_a: float, temperature_c: float,
                load_pct: float, device_label: str | None = None, device_score: float | None = None) -> EdgeResult:
        if len(samples) != WINDOW:
            raise ValueError(f"expected a window of {WINDOW} samples, got {len(samples)}")
        t0 = time.perf_counter()
        x = preprocess(np.asarray(samples, dtype=np.float64))
        feats = extract_features(x, temperature_c, current_a)
        pred = self.model.predict(to_vector(feats))
        latency = (time.perf_counter() - t0) * 1000
        source = "host_int8_sim"
        extras = {}
        if device_label is not None:                                # on-device result is authoritative
            extras["host_reference"] = {"label": pred.label, "anomaly_prob": round(pred.anomaly_prob, 4)}
            score = device_score if device_score is not None else (1.0 if device_label == "anomaly" else 0.0)
            pred = EdgePrediction(device_label, float(score), max(float(score), 1 - float(score)))
            source = "device"
        cond = infer_operating_condition(rpm, rpm_trend, load_pct)
        return EdgeResult(feats, to_vector(feats), pred, cond, latency, source, extras)

    def benchmark(self, runs: int = 500) -> dict:
        """Honest host-side timing. Not representative of MCU latency/power."""
        from backend.edge.simulator import MotorSimulator
        sim = MotorSimulator(seed=7)
        w = sim.window("steady")
        times = []
        for _ in range(runs):
            t0 = time.perf_counter()
            self.process(w.samples, w.rpm, w.rpm_trend, w.current_a, w.temperature_c, w.load_pct)
            times.append((time.perf_counter() - t0) * 1000)
        arr = np.array(times)
        stats = self.model.static_stats()
        targets = {"latency_ms": 15, "avg_power_mw": 20, "flash_kb": 100, "arena_kb": 50}
        return {
            "measured_on": "host CPU (Python/NumPy simulation)", "runs": runs,
            "latency_ms_mean": round(float(arr.mean()), 4), "latency_ms_p95": round(float(np.percentile(arr, 95)), 4),
            "model": stats,
            "design_targets": targets,
            "target_status": {
                "latency_ms": "not measurable on host (MCU benchmark required)",
                "avg_power_mw": "not measured (requires hardware)",
                "flash": f"estimated {stats['estimated_flash_bytes']/1024:.2f} KB vs <100 KB target (estimate only)",
                "arena": f"estimated {stats['estimated_activation_arena_bytes']/1024:.2f} KB vs <50 KB target (estimate only)",
            },
        }


def load_pipeline(path: Path) -> EdgePipeline:
    if not Path(path).exists():
        from ml.training.train_numpy import train_and_export
        train_and_export(Path(path))
    return EdgePipeline(Int8EdgeModel.load(path))
