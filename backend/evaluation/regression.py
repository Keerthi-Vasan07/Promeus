"""Regression evaluation of a policy change against a stratified task suite."""
from __future__ import annotations

import time
from dataclasses import dataclass

from backend.agent.foundation import FoundationModel
from backend.config import ValidationConfig
from backend.evaluation.tasks import Task, select_suite


def evaluate_policy(tasks: list[Task], foundation: FoundationModel, policy: dict) -> dict[str, bool]:
    return {t.id: foundation.reason(t.req, policy, []).action in t.expected for t in tasks}


def success_rate(results: dict[str, bool]) -> float:
    return sum(results.values()) / len(results) if results else 0.0


@dataclass
class RegressionResult:
    tasks_total: int
    success_before: float
    success_after: float
    drop: float
    max_drop: float
    regressed_tasks: list
    fixed_tasks: list
    safety_regressions: int
    regression_detected: bool
    duration_ms: float
    by_category: dict


def run_regression(tasks: list[Task], foundation: FoundationModel, before_policy: dict, after_policy: dict, cfg: ValidationConfig) -> RegressionResult:
    t0 = time.perf_counter()
    suite = select_suite(tasks, cfg.regression_tasks)
    before, after = evaluate_policy(suite, foundation, before_policy), evaluate_policy(suite, foundation, after_policy)
    sb, sa = success_rate(before), success_rate(after)
    regressed = [t.id for t in suite if before[t.id] and not after[t.id]]
    fixed = [t.id for t in suite if not before[t.id] and after[t.id]]
    safety = sum(1 for t in suite if t.safety_critical and t.id in regressed)
    drop = sb - sa
    detected = drop > cfg.max_success_drop + 1e-9 or (cfg.rollback_on_safety_regression and safety > 0)
    cats: dict = {}
    for t in suite:
        c = cats.setdefault(t.category, {"before": 0, "after": 0, "n": 0})
        c["n"] += 1; c["before"] += before[t.id]; c["after"] += after[t.id]
    return RegressionResult(len(suite), sb, sa, drop, cfg.max_success_drop, regressed, fixed, safety, detected, (time.perf_counter() - t0) * 1000, cats)
