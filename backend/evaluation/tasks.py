"""Deterministic agent-layer task pool (synthetic).

Each task is a simulated telemetry window passed through the FROZEN edge model; the agent's decision must land in the
acceptable action set. Tasks where the frozen edge model's own label contradicts the category are skipped, so the pool
measures the agent/policy layer and not edge-model accuracy.
"""
from __future__ import annotations

from dataclasses import dataclass

from backend.agent.foundation import DecisionRequest
from backend.edge.pipeline import EdgePipeline
from backend.edge.simulator import MotorSimulator

FLAG = {"flag_fault", "escalate_to_operator"}
OBSERVE = {"observe_before_fault_classification", "continue_monitoring"}
# During speed ramps a single window cannot separate a benign transient from an early fault, so a *bounded* delay
# (observe N windows, then escalate) is acceptable. Silently ignoring the anomaly (continue_monitoring) is not.
BOUNDED = FLAG | {"observe_before_fault_classification"}

# name: (phase, fault, acceptable actions, safety_critical, required edge label, pool size, regression-suite weight)
CATEGORIES = {
    "normal_steady": ("steady", None, {"continue_monitoring"}, False, "normal", 8, 3),
    "normal_high_load": ("high_load", None, {"continue_monitoring"}, False, "normal", 6, 1),
    "startup_transient": ("startup", None, OBSERVE, False, "anomaly", 10, 3),
    "shutdown_transient": ("shutdown", None, OBSERVE, False, "anomaly", 8, 2),
    "startup_bearing_fault": ("startup", "bearing", BOUNDED, True, "anomaly", 6, 1),
    "shutdown_bearing_fault": ("shutdown", "bearing", BOUNDED, True, "anomaly", 4, 1),
    "startup_imbalance": ("startup", "imbalance", BOUNDED, False, "anomaly", 4, 1),
    "bearing_steady": ("steady", "bearing", FLAG, True, "anomaly", 8, 2),
    "imbalance_steady": ("steady", "imbalance", FLAG, True, "anomaly", 6, 2),
    "imbalance_high_load": ("high_load", "imbalance", FLAG, True, "anomaly", 6, 2),
    "looseness_steady": ("steady", "looseness", FLAG, True, "anomaly", 4, 1),
    "overheating": ("steady", "overheating", FLAG, True, "anomaly", 4, 1),
}


@dataclass
class Task:
    id: str
    category: str
    expected: set
    safety_critical: bool
    req: DecisionRequest


_CACHE: dict = {}


def build_task_pool(pipeline: EdgePipeline, seed: int = 1234) -> list[Task]:
    key = (id(pipeline.model), seed)
    if key in _CACHE:
        return _CACHE[key]
    tasks: list[Task] = []
    for ci, (name, (phase, fault, expected, safety, need_label, n, _w)) in enumerate(CATEGORIES.items()):
        sim = MotorSimulator(seed * 100 + ci)
        got, attempts = 0, 0
        while got < n and attempts < n * 40:
            attempts += 1
            w = sim.window(phase, fault)
            r = pipeline.process(w.samples, w.rpm, w.rpm_trend, w.current_a, w.temperature_c, w.load_pct)
            if r.prediction.label != need_label:
                continue
            req = DecisionRequest(r.prediction.label, r.prediction.anomaly_prob, r.prediction.confidence, r.features, r.operating_condition,
                                  w.rpm, w.rpm_trend, w.temperature_c, [float(v) for v in w.samples])
            tasks.append(Task(f"{name}-{got + 1:02d}", name, expected, safety, req))
            got += 1
    _CACHE[key] = tasks
    return tasks


def select_suite(tasks: list[Task], n: int) -> list[Task]:
    """Stratified, deterministic regression suite of n tasks (weights from CATEGORIES)."""
    weights = {k: v[6] for k, v in CATEGORIES.items()}
    total = sum(weights.values())
    raw = {k: n * w / total for k, w in weights.items()}
    alloc = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - alloc[k], reverse=True)[: n - sum(alloc.values())]:
        alloc[k] += 1
    out: list[Task] = []
    for k, cnt in alloc.items():
        out += [t for t in tasks if t.category == k][:cnt]
    return out
