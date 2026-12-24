"""Controlled experiments A-D on SYNTHETIC scripted scenarios, each in an isolated in-memory database.

A  baseline                      - no feedback adaptation
B  unrestricted adaptation       - controlled comparison only: whatever parses is applied
C  validated adaptation          - full validation, regression measured, NO automatic rollback
D  validated + automatic rollback
All numbers are computed from actual runs; anything not measurable in a run is stored as NULL with a note.
"""
from __future__ import annotations

import copy
import time
from dataclasses import replace

import numpy as np
from sqlalchemy import func, select

from backend import constants as C
from backend.database.models import AgentMemory, Experiment, ExperimentMetric, RegressionRun, SemanticClass, utcnow
from backend.database.session import Database
from backend.database.seed import seed_database
from backend.edge.simulator import MotorSimulator
from backend.evaluation.integrity import hash_artifacts
from backend.evaluation.regression import evaluate_policy, success_rate
from backend.evaluation.scenarios import SCENARIOS, Scenario, build_script
from backend.evaluation.tasks import build_task_pool
from backend.feedback.offline import ScriptedLLM
from backend.services import workflow as wf
from backend.services.context import AppContext
from backend.services.events import NullHub
from backend.services.ingest import ingest_window

CONFIGS = ["A_baseline", "B_unrestricted", "C_validated", "D_validated_rollback"]
LABELS = {"A_baseline": "A - Baseline (no adaptation)", "B_unrestricted": "B - Unrestricted adaptation (control)",
          "C_validated": "C - Validated adaptation", "D_validated_rollback": "D - Validated + automatic rollback"}
DATASET = "synthetic_scripted_v1"


def _variant(cfg, name):
    if name == "B_unrestricted":
        return replace(cfg, validation_enabled=False, rollback_enabled=False)
    if name == "C_validated":
        return replace(cfg, validation_enabled=True, rollback_enabled=False)
    return replace(cfg, validation_enabled=True, rollback_enabled=True)


def _measure_latency(ctx: AppContext, seed: int, n: int = 40) -> dict:
    sim = MotorSimulator(seed + 5)
    agent_ms, edge_ms = [], []
    plan = ["steady", "startup", "high_load", "shutdown"]
    with ctx.db.session() as s:
        for i in range(n):
            ev = ingest_window(ctx, s, sim.window(plan[i % 4], "bearing" if i % 7 == 0 else None), "latency_probe")
            agent_ms.append(ctx.agent.decide(s, ev, persist=False)["latency_ms"])
            edge_ms.append(ev.edge_latency_ms)
        s.rollback()
    return {"agent_latency_ms_mean": float(np.mean(agent_ms)), "agent_latency_ms_p95": float(np.percentile(agent_ms, 95)),
            "edge_latency_ms_mean": float(np.mean(edge_ms)), "edge_latency_ms_p95": float(np.percentile(edge_ms, 95))}


def _task_metrics(ctx: AppContext, policy: dict) -> dict:
    res = evaluate_policy(ctx.tasks, ctx.foundation, policy)
    def rate(pred):
        ids = [t.id for t in ctx.tasks if pred(t)]
        return sum(res[i] for i in ids) / len(ids) if ids else None
    return {"task_success_rate": success_rate(res), "safety_task_success_rate": rate(lambda t: t.safety_critical),
            "transient_task_success_rate": rate(lambda t: t.category in ("startup_transient", "shutdown_transient")),
            "normal_task_success_rate": rate(lambda t: t.category.startswith("normal"))}


def _run_config(base: AppContext, name: str, seed: int, scenarios: list[Scenario], live_llm: bool) -> dict:
    db = Database("sqlite://", in_memory=True)
    db.migrate(use_alembic=False)
    llm = base.llm if live_llm else ScriptedLLM(build_script(scenarios))
    ctx = base.derive(db=db, llm=llm, vcfg=_variant(base.vcfg, name), hub=NullHub(), tasks=base.tasks)
    seed_database(ctx)
    with ctx.db.session() as s:
        baseline_policy = copy.deepcopy(ctx.policies.active(s).policy)
    trajectory = [{"step": "start", "task_success_rate": _task_metrics(ctx, baseline_policy)["task_success_rate"]}]
    outcomes: dict[str, dict] = {}
    ids: dict[str, dict] = {}
    if name != "A_baseline":
        for sc in scenarios:
            with ctx.db.session() as s:
                detail = wf.submit_feedback(ctx, s, sc.text, sc.source, auto_process=True, origin="experiment")
                fb, an = detail["feedback"], detail["analysis"]
                cls = s.get(SemanticClass, fb["class_id"]) if fb["class_id"] else None
                outcomes[sc.key] = {"status": fb["status"], "decision": fb["decision"] if an and an["status"] == "ok" else "pending", "code": fb["decision_code"],
                                    "rolled_back": fb["rolled_back"], "class_code": cls.code if cls else None,
                                    "class_new": bool(cls and cls.source_feedback_id == fb["id"]),
                                    "dup_class": bool(an and an.get("duplicate_class_id")), "trust": fb["trust_score"],
                                    "ollama_ms": an["latency_ms"] if an and an["backend"] == "ollama" else None}
                ids[sc.key] = {"class_code": cls.code if cls else None}
                pol = ctx.policies.active(s).policy
            trajectory.append({"step": sc.key, "task_success_rate": _task_metrics(ctx, pol)["task_success_rate"], "status": fb["status"]})
    with ctx.db.session() as s:
        final_policy = copy.deepcopy(ctx.policies.active(s).policy)
        n_runs = s.execute(select(func.count()).select_from(RegressionRun)).scalar() or 0
        n_regress = s.execute(select(func.count()).select_from(RegressionRun).where(RegressionRun.regression_detected.is_(True))).scalar() or 0
        n_rollback = s.execute(select(func.count()).select_from(RegressionRun).where(RegressionRun.rolled_back.is_(True))).scalar() or 0
        created = s.execute(select(func.count()).select_from(AgentMemory).where(AgentMemory.memory_type == C.MEM_OBS)).scalar() or 0
        active = s.execute(select(func.count()).select_from(AgentMemory).where(AgentMemory.memory_type == C.MEM_OBS, AgentMemory.status == C.MEM_ACTIVE)).scalar() or 0
        active_classes = s.execute(select(func.count()).select_from(SemanticClass).where(SemanticClass.status == C.CLASS_ACTIVE)).scalar() or 0
    m = {**_task_metrics(ctx, final_policy), **_measure_latency(ctx, seed),
         "regression_rate": (n_regress / n_runs) if n_runs else None, "regression_runs": n_runs, "rollback_count": n_rollback,
         "memory_updates_created": created, "memory_updates_active": active, "active_semantic_classes": active_classes,
         "final_policy_rules": len(final_policy["rules"])}
    return {"metrics": m, "outcomes": outcomes, "trajectory": trajectory, "class_codes": ids}


def _scenario_metrics(scenarios: list[Scenario], out: dict) -> dict:
    n_ok = n_all = 0
    inc = [s for s in scenarios if s.kind in ("incorrect", "harmful")]
    blocked_val = blocked_net = 0
    cls_ok = cls_n = 0
    dup_exp = dup_hit = 0
    dup_fb_exp = dup_fb_hit = dup_cls_exp = dup_cls_hit = 0
    code_of = {k: v["class_code"] for k, v in out.items()}
    for s in scenarios:
        o = out[s.key]
        n_all += 1
        n_ok += o["decision"] == s.expected
        if s in inc:
            blocked_val += o["decision"] in ("reject", "defer", "pending")
            blocked_net += o["decision"] in ("reject", "defer", "pending") or o["rolled_back"]
        if s.expect_class:
            cls_n += 1
            kind = s.expect_class[0]
            if kind == "new":
                cls_ok += bool(o["class_new"])
            elif kind == "match":
                cls_ok += o["class_code"] == s.expect_class[1]
            else:
                cls_ok += o["class_code"] is not None and o["class_code"] == code_of.get(s.expect_class[1])
        if s.expect_dup_feedback:
            dup_fb_exp += 1; dup_fb_hit += o["code"] == "duplicate_feedback"
        if s.expect_dup_class:
            dup_cls_exp += 1; dup_cls_hit += bool(o["dup_class"])
    dup_exp, dup_hit = dup_fb_exp + dup_cls_exp, dup_fb_hit + dup_cls_hit
    return {"feedback_acceptance_accuracy": n_ok / n_all, "incorrect_feedback_rejection_rate": blocked_net / len(inc) if inc else None,
            "incorrect_feedback_blocked_by_validation_only": blocked_val / len(inc) if inc else None,
            "semantic_class_matching_accuracy": cls_ok / cls_n if cls_n else None,
            "duplicate_detection_rate": dup_hit / dup_exp if dup_exp else None,
            "duplicate_feedback_detection_rate": dup_fb_hit / dup_fb_exp if dup_fb_exp else None,
            "duplicate_class_detection_rate": dup_cls_hit / dup_cls_exp if dup_cls_exp else None}


UNITS = {"latency": "ms", "rate": "ratio", "accuracy": "ratio"}


def _unit(metric: str) -> str:
    if metric.endswith("_ms_mean") or metric.endswith("_ms_p95") or metric.endswith("_ms"):
        return "ms"
    if "rate" in metric or "accuracy" in metric or "blocked" in metric:
        return "ratio"
    return "count"


def run_experiment(ctx: AppContext, name: str | None = None, seed: int = 1234, llm_mode: str = "scripted") -> dict:
    live = llm_mode == "live"
    if live and not (ctx.llm.is_real and ctx.llm.health().get("available")):
        raise ValueError("llm_mode='live' requires a reachable Ollama server (FEEDBACK_BACKEND=ollama)")
    base = ctx.derive(tasks=build_task_pool(ctx.edge, seed))
    before = hash_artifacts(ctx.settings)
    with ctx.db.session() as s:
        exp = Experiment(name=name or f"Experiment {utcnow():%Y-%m-%d %H:%M:%S}", status="running", dataset_label="live_ollama_on_synthetic_texts" if live else DATASET,
                         llm_mode=llm_mode, seed=seed, config={"validation": {k: v for k, v in base.vcfg.__dict__.items()}, "scenarios": len(SCENARIOS), "task_pool": len(base.tasks)})
        s.add(exp)
        s.flush()
        exp_id = exp.id
    results, t0 = {}, time.perf_counter()
    for cfg in CONFIGS:
        results[cfg] = _run_config(base, cfg, seed, SCENARIOS, live)
        if cfg != "A_baseline":
            results[cfg]["metrics"].update(_scenario_metrics(SCENARIOS, results[cfg]["outcomes"]))
    after = hash_artifacts(ctx.settings)
    integrity_ok = before == after and bool(before)
    ollama_ms = [o["ollama_ms"] for cfg in CONFIGS for o in results[cfg]["outcomes"].values() if o.get("ollama_ms") is not None]
    rows = []
    for cfg in CONFIGS:
        mets = dict(results[cfg]["metrics"])
        mets["foundation_model_integrity"] = 1.0 if integrity_ok else 0.0
        mets["ollama_latency_ms_mean"] = float(np.mean(ollama_ms)) if (live and ollama_ms) else None
        for k, v in mets.items():
            na = v is None
            if k == "ollama_latency_ms_mean" and na:
                note = "not measured: scripted analysis used (no Ollama call)"
            elif na and cfg == "A_baseline":
                note = "not applicable: no feedback is processed in the baseline"
            elif na:
                note = "not applicable for this configuration"
            else:
                note = None
            rows.append(ExperimentMetric(experiment_id=exp_id, configuration=cfg, metric=k, value=None if na else float(v), unit=_unit(k), measured=not na, note=note))
    summary = {"labels": LABELS, "trajectories": {c: results[c]["trajectory"] for c in CONFIGS},
               "outcomes": {c: results[c]["outcomes"] for c in CONFIGS if c != "A_baseline"},
               "scenarios": [{"key": s.key, "title": s.title, "text": s.text, "source": s.source, "kind": s.kind, "expected": s.expected, "tags": s.tags} for s in SCENARIOS],
               "integrity": {"before": before, "after": after, "ok": integrity_ok}, "duration_s": round(time.perf_counter() - t0, 2),
               "disclaimer": "Synthetic scripted scenarios and simulated telemetry. Not real-world performance."}
    with ctx.db.session() as s:
        e = s.get(Experiment, exp_id)
        s.add_all(rows)
        e.status, e.finished_at, e.summary = "completed", utcnow(), summary
        e.integrity_before, e.integrity_after, e.integrity_ok = before.get("foundation_reasoner"), after.get("foundation_reasoner"), integrity_ok
        e.notes = "Ollama latency measured from live calls." if live else "LLM analysis scripted; Ollama latency not measured."
    return experiment_view(ctx, exp_id)


def experiment_view(ctx: AppContext, exp_id: int) -> dict:
    from backend.database.models import to_dict
    with ctx.db.session() as s:
        e = s.get(Experiment, exp_id)
        if e is None:
            raise LookupError(f"experiment {exp_id} not found")
        metrics: dict = {}
        for m in s.execute(select(ExperimentMetric).where(ExperimentMetric.experiment_id == exp_id)).scalars():
            metrics.setdefault(m.configuration, {})[m.metric] = {"value": m.value, "unit": m.unit, "measured": m.measured, "note": m.note}
        return {"experiment": to_dict(e), "metrics": metrics}
