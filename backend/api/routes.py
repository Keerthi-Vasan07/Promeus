"""REST API. Every endpoint persists through the services layer; errors are mapped centrally in main.py."""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Query, Request, WebSocket, WebSocketDisconnect
from sqlalchemy import Integer, func, select

from backend import constants as C
from backend.api import schemas as S
from backend.api.acquisition_routes import router as acquisition_router
from backend.database.models import (AgentDecision, AgentMemory, AuditLog, ClassProposal, Experiment, FeedbackAnalysis, FeedbackRecord,
                                     FeedbackSource, RegressionRun, SemanticClass, SensorEvent, TrustScore, ValidationResult, to_dict, utcnow)
from backend.evaluation import experiments as exps
from backend.evaluation.integrity import verify_models
from backend.knowledge.vector_index import HAVE_FAISS
from backend.services import workflow as wf
from backend.services.audit import audit, verify_chain
from backend.services.context import AppContext
from backend.services.ingest import event_dict, ingest_external, ingest_window
from backend.services.simulation import SimulationRunner

router = APIRouter(prefix="/api")
router.include_router(acquisition_router)


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def _require_authorized(session, source_id: str) -> FeedbackSource:
    src = session.get(FeedbackSource, source_id)
    if src is None:
        raise LookupError(f"unknown source '{source_id}'")
    if not src.can_approve:
        raise PermissionError(f"source '{source_id}' is not authorised for this operation")
    return src


# ============================================================================ system
@router.get("/health", tags=["system"])
def health(ctx: AppContext = Depends(get_ctx)):
    ctx.db.ping()
    return {"status": "ok", "database": "ok", "time": utcnow().isoformat() + "Z"}


@router.get("/system/status", tags=["system"])
def system_status(ctx: AppContext = Depends(get_ctx)):
    llm_health = ctx.llm.health()
    with ctx.db.session() as s:
        cnt = lambda q: s.execute(q).scalar() or 0
        fb = lambda *st: cnt(select(func.count()).select_from(FeedbackRecord).where(FeedbackRecord.status.in_(st)))
        pol = ctx.policies.active(s)
        latest = s.execute(select(SensorEvent).order_by(SensorEvent.id.desc()).limit(1)).scalar_one_or_none()
        integrity = verify_models(s, ctx.settings)
        recent = [{"ts": a.ts.isoformat() + "Z", "actor": a.actor, "action": a.action, "message": a.message}
                  for a in s.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(14)).scalars()]
        return {
            "health": {"api": "ok", "database": "ok", "database_url_kind": ctx.db.url.split(":")[0],
                       "ollama": {**llm_health, "role": "feedback analysis", "backend": ctx.llm.backend, "is_real": ctx.llm.is_real},
                       "embedding": ctx.embedder.info(), "vector_index": "faiss" if HAVE_FAISS else "numpy",
                       "foundation": {"backend": ctx.foundation.backend, "model": ctx.foundation.model_name, "frozen": True},
                       "simulation": ctx.sim.status() if ctx.sim else {"running": False}},
            "counts": {"feedback_total": cnt(select(func.count()).select_from(FeedbackRecord)),
                       "approved": fb(C.MEMORY_UPDATED, C.APPROVED), "rejected": fb(C.REJECTED), "rolled_back": fb(C.ROLLED_BACK),
                       "pending": fb(*C.PENDING_STATES),
                       "active_classes": cnt(select(func.count()).select_from(SemanticClass).where(SemanticClass.status == C.CLASS_ACTIVE)),
                       "pending_classes": cnt(select(func.count()).select_from(SemanticClass).where(SemanticClass.status == C.CLASS_PENDING)),
                       "memory_updates": cnt(select(func.count()).select_from(AgentMemory).where(AgentMemory.memory_type == C.MEM_OBS, AgentMemory.status == C.MEM_ACTIVE)),
                       "sensor_events": cnt(select(func.count()).select_from(SensorEvent)),
                       "decisions": cnt(select(func.count()).select_from(AgentDecision))},
            "policy": {"version": pol.version, "id": pol.id, "rules": len(pol.policy.get("rules", []))},
            "current_condition": latest.operating_condition if latest else None,
            "latest_edge": {"label": latest.edge_label, "confidence": latest.edge_confidence, "ts": latest.ts.isoformat() + "Z", "scenario": latest.scenario} if latest else None,
            "models": integrity["models"], "integrity_ok": integrity["ok"], "recent_activity": recent,
            "validation_config": {k: v for k, v in ctx.vcfg.__dict__.items()},
        }


@router.get("/system/audit", tags=["system"])
def audit_log(limit: int = Query(100, ge=1, le=500), ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        rows = s.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).scalars()
        return {"items": [to_dict(r) for r in rows], "chain": verify_chain(s)}


# ============================================================================ sensors
def _decision_for(s, event_id: int):
    d = s.execute(select(AgentDecision).where(AgentDecision.sensor_event_id == event_id).order_by(AgentDecision.id.desc()).limit(1)).scalar_one_or_none()
    return to_dict(d) if d else None


@router.post("/sensors/telemetry", tags=["sensors"])
def post_telemetry(body: S.TelemetryIn, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        ev = ingest_external(ctx, s, body.model_dump())
        decision = ctx.agent.decide(s, ev) if body.decide else None
        payload = {"event": event_dict(ev, include_samples=False), "decision": decision}
    ctx.hub.publish({"type": "telemetry", "data": {"event": {**payload["event"], "samples": body.samples}, "decision": decision}})
    return payload


@router.get("/sensors/latest", tags=["sensors"])
def sensors_latest(ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        ev = s.execute(select(SensorEvent).order_by(SensorEvent.id.desc()).limit(1)).scalar_one_or_none()
        if ev is None:
            return {"event": None, "decision": None}
        return {"event": event_dict(ev, include_samples=True), "decision": _decision_for(s, ev.id)}


@router.get("/sensors/history", tags=["sensors"])
def sensors_history(limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0), condition: str | None = None, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        q = select(SensorEvent)
        if condition:
            q = q.where(SensorEvent.operating_condition == condition)
        total = s.execute(select(func.count()).select_from(q.subquery())).scalar()
        rows = s.execute(q.order_by(SensorEvent.id.desc()).offset(offset).limit(limit)).scalars().all()
        return {"total": total, "items": [event_dict(r) for r in rows]}


def _runner(ctx: AppContext) -> SimulationRunner:
    if ctx.sim is None:
        ctx.sim = SimulationRunner(ctx)
    return ctx.sim


@router.get("/sensors/simulation/status", tags=["sensors"])
def sim_status(ctx: AppContext = Depends(get_ctx)):
    return _runner(ctx).status()


@router.post("/sensors/simulation/start", tags=["sensors"])
async def sim_start(body: S.SimStart, ctx: AppContext = Depends(get_ctx)):
    return _runner(ctx).start(body.scenario, body.fault, body.interval_s)


@router.post("/sensors/simulation/stop", tags=["sensors"])
async def sim_stop(ctx: AppContext = Depends(get_ctx)):
    return await _runner(ctx).stop()


@router.post("/sensors/simulation/step", tags=["sensors"])
def sim_step(body: S.SimStart | None = None, ctx: AppContext = Depends(get_ctx)):
    r = _runner(ctx)
    if body:
        r.configure(body.scenario, body.fault, body.interval_s)
    return r.step()


@router.get("/sensors/benchmark", tags=["sensors"])
def benchmark(runs: int = Query(300, ge=10, le=5000), ctx: AppContext = Depends(get_ctx)):
    return ctx.edge.benchmark(runs)


# ============================================================================ agent
@router.post("/agent/decide", tags=["agent"])
def agent_decide(body: S.DecideIn, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        if body.sensor_event_id:
            ev = s.get(SensorEvent, body.sensor_event_id)
            if ev is None:
                raise LookupError(f"sensor event {body.sensor_event_id} not found")
        else:
            w = _runner(ctx).sim.window(body.phase or "steady", body.fault)
            ev = ingest_window(ctx, s, w, "manual_decide")
        return {"event": event_dict(ev), "decision": ctx.agent.decide(s, ev)}


@router.get("/agent/history", tags=["agent"])
def agent_history(limit: int = Query(50, ge=1, le=500), action: str | None = None, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        q = select(AgentDecision)
        if action:
            q = q.where(AgentDecision.action == action)
        rows = s.execute(q.order_by(AgentDecision.id.desc()).limit(limit)).scalars().all()
        return {"items": [to_dict(r) for r in rows]}


@router.get("/agent/status", tags=["agent"])
def agent_status(ctx: AppContext = Depends(get_ctx)):
    from backend.agent.tools import TOOLS
    with ctx.db.session() as s:
        pol = ctx.policies.active(s)
        n = s.execute(select(func.count()).select_from(AgentDecision)).scalar()
        by_action = dict(s.execute(select(AgentDecision.action, func.count()).group_by(AgentDecision.action)).all())
        avg = s.execute(select(func.avg(AgentDecision.latency_ms))).scalar()
        return {"status": "active", "foundation": {"backend": ctx.foundation.backend, "model": ctx.foundation.model_name, "frozen": True,
                                                   "note": "Feedback never modifies foundation-model weights/parameters; only memory and versioned policy change."},
                "policy_version": pol.version, "policy": pol.policy, "tools_available": sorted(TOOLS), "decisions_total": n,
                "decisions_by_action": by_action, "avg_latency_ms": avg}


# ============================================================================ feedback
@router.post("/feedback/submit", tags=["feedback"])
def feedback_submit(body: S.FeedbackSubmit, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        return wf.submit_feedback(ctx, s, body.text, body.source_id, body.auto_process)


@router.post("/feedback/analyze", tags=["feedback"])
def feedback_analyze(body: S.FeedbackAnalyzeIn, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        return wf.analyze_feedback(ctx, s, body.feedback_id)


@router.get("/feedback/history", tags=["feedback"])
def feedback_history(limit: int = Query(50, ge=1, le=500), status: str | None = None, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        q = select(FeedbackRecord)
        if status:
            q = q.where(FeedbackRecord.status == status)
        rows = s.execute(q.order_by(FeedbackRecord.id.desc()).limit(limit)).scalars().all()
        items = []
        for r in rows:
            a = s.execute(select(FeedbackAnalysis).where(FeedbackAnalysis.feedback_id == r.id).order_by(FeedbackAnalysis.id.desc()).limit(1)).scalar_one_or_none()
            c = s.get(SemanticClass, r.class_id) if r.class_id else None
            d = to_dict(r)
            d.update(public_id=wf.fid(r.id), intent=a.intent if a else None, condition=a.condition if a else None, behavior=a.behavior if a else None,
                     class_code=c.code if c else None, class_name=c.name if c else None, analysis_backend=a.backend if a else None)
            items.append(d)
        return {"items": items}


@router.get("/feedback/sources", tags=["feedback"])
def feedback_sources(ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        return {"items": [to_dict(r) for r in s.execute(select(FeedbackSource).order_by(FeedbackSource.base_trust.desc())).scalars()]}


@router.get("/feedback/llm-status", tags=["feedback"])
def feedback_llm_status(ctx: AppContext = Depends(get_ctx)):
    return {**ctx.llm.health(), "backend": ctx.llm.backend, "is_real": ctx.llm.is_real, "configured_model": ctx.llm.model,
            "lifecycle": C.LIFECYCLE, "vocabulary": {"conditions": C.CONDITIONS, "observations": C.OBSERVATIONS, "behaviors": C.BEHAVIORS}}


@router.get("/feedback/{feedback_id}", tags=["feedback"])
def feedback_get(feedback_id: int, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        return wf.feedback_detail(ctx, s, feedback_id)


# ============================================================================ semantic classes
@router.get("/classes", tags=["classes"])
def classes_list(status: str | None = None, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        q = select(SemanticClass).order_by(SemanticClass.id)
        if status:
            q = q.where(SemanticClass.status == status)
        classes = [to_dict(c) for c in s.execute(q).scalars()]
        counts = dict(s.execute(select(FeedbackRecord.class_id, func.count()).where(FeedbackRecord.class_id.is_not(None)).group_by(FeedbackRecord.class_id)).all())
        for c in classes:
            c["feedback_count"] = counts.get(c["id"], 0)
        props = [to_dict(p) for p in s.execute(select(ClassProposal).order_by(ClassProposal.id.desc())).scalars()]
        return {"classes": classes, "relationships": ctx.classes.relationships(s), "proposals": props, "duplicates": ctx.classes.duplicate_pairs(s),
                "thresholds": {"match": ctx.classes.match_thr, "duplicate": ctx.classes.dup_thr}, "embedding": ctx.embedder.info()}


@router.post("/classes/propose", tags=["classes"])
def classes_propose(body: S.ClassPropose, ctx: AppContext = Depends(get_ctx)):
    from backend.knowledge.classes import ClassMatch
    with ctx.db.session() as s:
        if s.get(FeedbackSource, body.proposer_id) is None:
            raise LookupError(f"unknown source '{body.proposer_id}'")
        vec = ctx.embedder.embed_one(ctx.classes.text_of(body.name, body.description))
        hits = ctx.classes._index(s).search(vec, 3)
        by_id = {c.id: c for c in ctx.classes.live_classes(s)}
        similar = [{"class_id": i, "code": by_id[i].code, "name": by_id[i].name, "score": round(sc, 3)} for i, sc in hits if i in by_id]
        if similar and similar[0]["score"] >= ctx.classes.dup_thr:
            raise ValueError(f"semantic duplicate of {similar[0]['code']} '{similar[0]['name']}' (similarity {similar[0]['score']}); merge or reuse instead")
        parent = ctx.classes.by_code(s, body.parent_code) if body.parent_code else None
        cls, prop = ctx.classes.create_proposal(s, None, ClassMatch(proposal_needed=True, proposed_name=body.name, proposed_description=body.description,
                                                                    parent_class_id=parent.id if parent else None, similar=similar), actor=body.proposer_id)
        audit(s, body.proposer_id, "class.proposed", "class", cls.id, f"{cls.code} '{cls.name}' proposed manually (pending approval)")
        return {"class": to_dict(cls), "proposal": to_dict(prop), "similar": similar}


@router.get("/classes/{class_id}", tags=["classes"])
def classes_get(class_id: int, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        c = s.get(SemanticClass, class_id)
        if c is None:
            raise LookupError(f"class {class_id} not found")
        rels = [r for r in ctx.classes.relationships(s) if class_id in (r["from_class_id"], r["to_class_id"])]
        fbs = s.execute(select(FeedbackRecord.id, FeedbackRecord.text, FeedbackRecord.status).where(FeedbackRecord.class_id == class_id).order_by(FeedbackRecord.id.desc()).limit(20)).all()
        children = [to_dict(x) for x in s.execute(select(SemanticClass).where(SemanticClass.parent_id == class_id)).scalars()]
        return {"class": to_dict(c), "history": ctx.classes.history(s, class_id), "relationships": rels, "similar": ctx.classes.similar_to(s, c),
                "children": children, "feedback": [{"id": i, "public_id": wf.fid(i), "text": t, "status": st} for i, t, st in fbs]}


@router.post("/classes/{class_id}/approve", tags=["classes"])
def classes_approve(class_id: int, body: S.ClassDecision, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        _require_authorized(s, body.approver_id)
        c = s.get(SemanticClass, class_id)
        if c is None:
            raise LookupError(f"class {class_id} not found")
        if c.status != C.CLASS_PENDING:
            raise ValueError(f"class {c.code} is {c.status}; only pending proposals can be approved")
        ctx.classes.activate(s, c, body.approver_id, body.reason or "manual approval")
        audit(s, body.approver_id, "class.approved", "class", c.id, f"{c.code} '{c.name}' approved manually")
        return to_dict(c)


@router.post("/classes/{class_id}/reject", tags=["classes"])
def classes_reject(class_id: int, body: S.ClassDecision, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        _require_authorized(s, body.approver_id)
        c = s.get(SemanticClass, class_id)
        if c is None:
            raise LookupError(f"class {class_id} not found")
        if c.status != C.CLASS_PENDING:
            raise ValueError(f"class {c.code} is {c.status}; only pending proposals can be rejected")
        ctx.classes.reject(s, c, body.approver_id, body.reason or "manual rejection")
        audit(s, body.approver_id, "class.rejected", "class", c.id, f"{c.code} '{c.name}' rejected manually")
        return to_dict(c)


@router.post("/classes/{class_id}/merge", tags=["classes"])
def classes_merge(class_id: int, body: S.ClassMerge, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        _require_authorized(s, body.approver_id)
        src, dst = s.get(SemanticClass, class_id), s.get(SemanticClass, body.into_id)
        if src is None or dst is None:
            raise LookupError("class not found")
        ctx.classes.merge(s, src, dst, body.approver_id, body.reason or "duplicate classes")
        audit(s, body.approver_id, "class.merged", "class", src.id, f"{src.code} merged into {dst.code}")
        return {"merged": to_dict(src), "target": to_dict(dst)}


# ============================================================================ validation
@router.post("/validation/run", tags=["validation"])
def validation_run(body: S.ValidationRunIn, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        return wf.validate_and_apply(ctx, s, body.feedback_id)


@router.get("/validation/history", tags=["validation"])
def validation_history(limit: int = Query(50, ge=1, le=300), ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        rows = s.execute(select(FeedbackRecord).where(FeedbackRecord.decision.is_not(None)).order_by(FeedbackRecord.decided_at.desc()).limit(limit)).scalars().all()
        items = []
        for fb in rows:
            t = s.execute(select(TrustScore).where(TrustScore.feedback_id == fb.id).order_by(TrustScore.id.desc()).limit(1)).scalar_one_or_none()
            r = s.execute(select(RegressionRun).where(RegressionRun.feedback_id == fb.id).order_by(RegressionRun.id.desc()).limit(1)).scalar_one_or_none()
            last = s.execute(select(ValidationResult.run_id).where(ValidationResult.feedback_id == fb.id).order_by(ValidationResult.id.desc()).limit(1)).scalar()
            stages = [{"stage": v.stage, "status": v.status, "score": v.score, "message": v.message} for v in s.execute(
                select(ValidationResult).where(ValidationResult.feedback_id == fb.id, ValidationResult.run_id == last).order_by(ValidationResult.stage_order)).scalars()] if last else []
            items.append({"feedback_id": fb.id, "public_id": wf.fid(fb.id), "text": fb.text, "source_id": fb.source_id, "status": fb.status, "decision": fb.decision,
                          "decision_code": fb.decision_code, "decision_reason": fb.decision_reason, "decided_at": fb.decided_at.isoformat() + "Z" if fb.decided_at else None,
                          "trust": to_dict(t) if t else None, "regression": to_dict(r) if r else None, "stages": stages})
        agg = {"total": len(items), "approved": sum(i["decision"] == "approve" for i in items), "rejected": sum(i["decision"] == "reject" for i in items),
               "deferred": sum(i["decision"] == "defer" for i in items)}
        return {"items": items, "summary": agg}


@router.get("/validation/config", tags=["validation"])
def validation_config(ctx: AppContext = Depends(get_ctx)):
    return {"config": {k: v for k, v in ctx.vcfg.__dict__.items()},
            "notes": ["All values are environment-configurable (TRUST_THRESHOLD, REQUIRED_CONFIRMATIONS, REGRESSION_TASKS, MAX_SUCCESS_DROP, ROLLBACK_ENABLED).",
                      "required_confirmations counts DISTINCT independent sources including the submitter; LLM output never counts.",
                      "An authorised source may approve without additional confirmations but is still subject to trust, safety and regression checks."],
            "safety_constraints": {"suppressible_observations": sorted(C.SUPPRESSIBLE_OBSERVATIONS), "suppressible_conditions": sorted(C.SUPPRESSIBLE_CONDITIONS)}}


# ============================================================================ memory
@router.get("/memory", tags=["memory"])
def memory_get(ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        snap = ctx.memory.snapshot(s)
        pol = ctx.policies.active(s)
        snap["policy"] = {"id": pol.id, "version": pol.version, "policy": pol.policy, "reason": pol.reason}
        return snap


@router.get("/memory/versions", tags=["memory"])
def memory_versions(ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        return {"items": ctx.policies.versions(s)}


@router.post("/memory/update", tags=["memory"])
def memory_update(body: S.MemoryUpdateIn, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        return wf.process_structured_update(ctx, s, body.condition, body.observation, body.recommended_behavior, body.reason or "manual structured update",
                                            body.source_id, body.class_code)


@router.post("/memory/rollback", tags=["memory"])
def memory_rollback(body: S.MemoryRollbackIn, ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        return wf.rollback_policy(ctx, s, body.version_id, body.actor, body.reason)


@router.post("/memory/consolidate", tags=["memory"])
def memory_consolidate(ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        res = ctx.memory.consolidate(s)
        audit(s, "system", "memory.consolidated", "memory", None, f"short-term consolidation: {res}")
        return res


# ============================================================================ evaluation
@router.get("/evaluation/experiments", tags=["evaluation"])
def eval_experiments(ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        rows = s.execute(select(Experiment).order_by(Experiment.id.desc()).limit(50)).scalars().all()
        return {"items": [{k: v for k, v in to_dict(e).items() if k != "summary"} for e in rows]}


@router.get("/evaluation/experiments/{exp_id}", tags=["evaluation"])
def eval_experiment(exp_id: int, ctx: AppContext = Depends(get_ctx)):
    return exps.experiment_view(ctx, exp_id)


@router.post("/evaluation/run", tags=["evaluation"])
def eval_run(body: S.EvalRunIn, ctx: AppContext = Depends(get_ctx)):
    return exps.run_experiment(ctx, body.name, body.seed, body.llm_mode)


@router.get("/evaluation/metrics", tags=["evaluation"])
def eval_metrics(ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        last = s.execute(select(Experiment).where(Experiment.status == "completed").order_by(Experiment.id.desc()).limit(1)).scalar_one_or_none()
        lat = s.execute(select(func.avg(AgentDecision.latency_ms), func.count())).one()
        edge = s.execute(select(func.avg(SensorEvent.edge_latency_ms))).scalar()
        ollama = s.execute(select(func.avg(FeedbackAnalysis.latency_ms), func.count()).where(FeedbackAnalysis.backend == "ollama", FeedbackAnalysis.status == "ok")).one()
        regs = s.execute(select(func.count(), func.sum(RegressionRun.rolled_back.cast(Integer)), func.avg(RegressionRun.success_after)).select_from(RegressionRun)).one()
        live = {"agent_latency_ms_mean": lat[0], "agent_decisions": lat[1], "edge_latency_ms_mean": edge, "edge_latency_note": "host CPU simulation, not MCU",
                "ollama_latency_ms_mean": ollama[0], "ollama_calls": ollama[1],
                "ollama_latency_note": None if ollama[1] else "no real Ollama call recorded yet (not measured)",
                "regression_runs": regs[0], "rollbacks": int(regs[1] or 0)}
        integrity = verify_models(s, ctx.settings)
        latest = exps.experiment_view(ctx, last.id) if last else None
    return {"live": live, "integrity": integrity, "latest_experiment": latest, "edge_benchmark": ctx.edge.benchmark(100)}


@router.get("/evaluation/integrity", tags=["evaluation"])
def eval_integrity(ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        return verify_models(s, ctx.settings)


@router.get("/evaluation/regressions", tags=["evaluation"])
def eval_regressions(limit: int = Query(30, ge=1, le=200), ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        rows = s.execute(select(RegressionRun).order_by(RegressionRun.id.desc()).limit(limit)).scalars().all()
        return {"items": [to_dict(r) for r in rows]}


# ============================================================================ websocket
ws_router = APIRouter()


@ws_router.websocket("/ws/live")
async def ws_live(ws: WebSocket):
    import asyncio
    ctx: AppContext = ws.app.state.ctx
    await ws.accept()
    q = ctx.hub.subscribe()
    await ws.send_json({"type": "hello", "ts": time.time(), "simulation": ctx.sim.status() if ctx.sim else {"running": False}})

    async def sender():
        while True:
            await ws.send_json(await q.get())

    task = asyncio.create_task(sender())
    try:
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_json({"type": "pong", "ts": time.time()})
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        ctx.hub.unsubscribe(q)
