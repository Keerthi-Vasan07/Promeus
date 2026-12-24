"""End-to-end feedback workflow.

SUBMITTED -> ANALYZED -> CLASS_MATCHED / CLASS_PROPOSED -> VALIDATING -> APPROVED / REJECTED / PENDING_CONFIRMATION
          -> (apply memory + versioned policy) -> regression -> MEMORY_UPDATED  or  ROLLED_BACK
"""
from __future__ import annotations

import uuid
from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import constants as C
from backend.database.models import (AgentMemory, AuditLog, ClassProposal, FeedbackAnalysis, FeedbackRecord, FeedbackSource,
                                     PolicyVersion, RegressionRun, SemanticClass, TrustScore, ValidationResult, to_dict, utcnow)
from backend.evaluation.regression import run_regression
from backend.knowledge.classes import ClassMatch
from backend.services.audit import audit
from backend.services.context import AppContext
from backend.validation.engine import ValidationOutcome

SUBSTANTIVE_REJECTIONS = {"contradiction", "safety_constraint", "injection_suspected", "invalid_structure", "low_trust", "unknown_condition"}


def fid(n: int) -> str:
    return f"FB_{n:03d}"


def _emit(ctx: AppContext, kind: str, **data) -> None:
    ctx.hub.publish({"type": kind, **data})


def _get_fb(session: Session, feedback_id: int) -> FeedbackRecord:
    fb = session.get(FeedbackRecord, feedback_id)
    if fb is None:
        raise LookupError(f"feedback {feedback_id} not found")
    return fb


def _latest_analysis(session: Session, feedback_id: int) -> FeedbackAnalysis | None:
    return session.execute(select(FeedbackAnalysis).where(FeedbackAnalysis.feedback_id == feedback_id).order_by(FeedbackAnalysis.id.desc()).limit(1)).scalar_one_or_none()


def _match_to_dict(m: ClassMatch) -> dict:
    return asdict(m)


def _match_from_dict(d: dict | None) -> ClassMatch | None:
    return ClassMatch(**d) if d else None


# ------------------------------------------------------------------------------------------------ submit / analyze
def submit_feedback(ctx: AppContext, session: Session, text: str, source_id: str, auto_process: bool = True, origin: str = "user") -> dict:
    src = session.get(FeedbackSource, source_id)
    if src is None:
        raise LookupError(f"unknown feedback source '{source_id}'")
    fb = FeedbackRecord(text=text.strip(), source_id=source_id, status=C.SUBMITTED, origin=origin)
    session.add(fb)
    session.flush()
    audit(session, source_id, "feedback.submitted", "feedback", fb.id, f"{fid(fb.id)} submitted by {source_id}", {"text": fb.text[:300]}, feedback_id=fb.id)
    _emit(ctx, "feedback", id=fb.id, status=fb.status)
    session.commit()
    return process_feedback(ctx, session, fb.id) if auto_process else feedback_detail(ctx, session, fb.id)


def analyze_feedback(ctx: AppContext, session: Session, feedback_id: int) -> dict:
    fb = _get_fb(session, feedback_id)
    if fb.status in (C.MEMORY_UPDATED, C.REJECTED, C.ROLLED_BACK, C.APPROVED, C.PENDING_CONFIRMATION):
        raise ValueError(f"{fid(fb.id)} is already {fb.status}; analysis can only run on new or analysis-pending feedback")
    outcome = ctx.analyzer.analyze(fb.text, ctx.classes.for_prompt(session))
    fa = FeedbackAnalysis(feedback_id=fb.id, backend=outcome.backend, model_name=outcome.model, status=outcome.status,
                          attempts=outcome.attempts, latency_ms=outcome.latency_ms, error=outcome.error, raw_response=outcome.raw)
    if outcome.status != "ok":
        session.add(fa)
        fb.status = C.ANALYSIS_PENDING
        audit(session, "system", "feedback.analysis_pending", "feedback", fb.id, f"{fid(fb.id)}: analysis pending ({outcome.error})", feedback_id=fb.id)
        _emit(ctx, "feedback", id=fb.id, status=fb.status)
        session.commit()
        return feedback_detail(ctx, session, fb.id)
    a = outcome.parsed
    cond = C.normalize_condition(a.condition)
    fa.intent, fa.condition, fa.observation, fa.behavior = a.intent, cond, a.observation, a.recommended_behavior
    fa.memory_key, fa.llm_confidence = C.memory_key(cond, a.observation, a.recommended_behavior), a.confidence
    match = ctx.classes.match(session, a)
    fa.matched_class_id, fa.match_score, fa.match_note = match.matched_class_id, match.score, match.note
    fa.duplicate_class_id, fa.duplicate_score = match.duplicate_of_id, match.duplicate_score
    if match.proposal_needed:
        fa.proposed_class_name, fa.proposed_class_description = match.proposed_name, match.proposed_description
    contras = ctx.memory.contradictions(session, cond, a.observation, a.recommended_behavior) if (cond and a.observation != "none_or_other" and a.recommended_behavior != "no_change") else []
    fa.conflict_flag = bool(contras) or a.conflicts_with_existing
    fa.conflict_detail = ("Contradicts validated memory " + ", ".join(f"#{m.id}" for m in contras)) if contras else (a.conflict_description or None)
    fa.parsed = {**a.model_dump(), "_class_match": _match_to_dict(match)}
    session.add(fa)
    session.flush()
    if match.proposal_needed:
        cls, _ = ctx.classes.create_proposal(session, fb.id, match, actor=fb.source_id)
        fb.class_id, fb.status = cls.id, C.CLASS_PROPOSED
        audit(session, fb.source_id, "class.proposed", "class", cls.id, f"{cls.code} '{cls.name}' proposed from {fid(fb.id)} (pending validation)", feedback_id=fb.id)
    elif match.matched_class_id:
        fb.class_id, fb.status = match.matched_class_id, C.CLASS_MATCHED
    else:
        fb.status = C.ANALYZED
    audit(session, "system", "feedback.analyzed", "feedback", fb.id, f"{fid(fb.id)} analysed by {outcome.backend}:{outcome.model} -> {fb.status}",
          {"intent": a.intent, "key": fa.memory_key, "latency_ms": round(outcome.latency_ms, 1)}, feedback_id=fb.id)
    _emit(ctx, "feedback", id=fb.id, status=fb.status)
    session.commit()
    return feedback_detail(ctx, session, fb.id)


def process_feedback(ctx: AppContext, session: Session, feedback_id: int) -> dict:
    detail = analyze_feedback(ctx, session, feedback_id)
    if detail["analysis"] and detail["analysis"]["status"] == "ok":
        return validate_and_apply(ctx, session, feedback_id)
    return detail


# ------------------------------------------------------------------------------------------------ validate / apply
def validate_and_apply(ctx: AppContext, session: Session, feedback_id: int) -> dict:
    fb = _get_fb(session, feedback_id)
    fa = _latest_analysis(session, fb.id)
    if fa is None or fa.status != "ok":
        raise ValueError(f"{fid(fb.id)} has no completed analysis (status {fb.status}); run analysis first")
    if fb.status in (C.MEMORY_UPDATED, C.REJECTED, C.ROLLED_BACK, C.APPROVED):
        raise ValueError(f"{fid(fb.id)} is already {fb.status}")
    cfg = ctx.vcfg
    fb.status = C.VALIDATING
    _emit(ctx, "feedback", id=fb.id, status=fb.status)
    match = _match_from_dict((fa.parsed or {}).get("_class_match"))
    outcome = ctx.validation.evaluate(session, fb, fa, match, cfg) if cfg.validation_enabled else ctx.validation.unrestricted(fb, fa)
    run_id = str(uuid.uuid4())
    for st in outcome.stages:
        session.add(ValidationResult(feedback_id=fb.id, run_id=run_id, stage=st.name, stage_order=st.order, status=st.status, score=st.score,
                                     message=st.message, details=st.details))
    if outcome.trust:
        t = outcome.trust
        session.add(TrustScore(feedback_id=fb.id, source_id=fb.source_id, score=t["score"], threshold=t["threshold"], reliability=t["reliability"],
                               context=t["context"], consistency=t["consistency"], quality=t["quality"], corroboration=t["corroboration"],
                               independent_sources=t["independent_sources"], required_sources=t["required_sources"], authorized=t["authorized"], passed=t["passed"]))
        fb.trust_score = t["score"]
    fb.decision, fb.decision_code, fb.decision_reason, fb.decided_at = outcome.decision, outcome.code, outcome.reason, utcnow()
    audit(session, "validation", "validation.decided", "feedback", fb.id, f"{fid(fb.id)}: {outcome.decision.upper()} ({outcome.code}) - {outcome.reason}",
          {"run_id": run_id, "trust": outcome.trust}, feedback_id=fb.id)
    src = session.get(FeedbackSource, fb.source_id)
    cls = session.get(SemanticClass, fb.class_id) if fb.class_id else None
    if outcome.decision == "reject":
        fb.status = C.REJECTED
        if src and outcome.code in SUBSTANTIVE_REJECTIONS:
            src.rejected_count += 1
        if outcome.duplicate_memory_id:
            mem = session.get(AgentMemory, outcome.duplicate_memory_id)
            if mem is not None:
                mem.support_count += 1          # recorded as supporting evidence for the already-active memory
        if cls is not None and cls.status == C.CLASS_PENDING and cls.source_feedback_id == fb.id:
            ctx.classes.reject(session, cls, "validation", f"originating feedback {fid(fb.id)} rejected ({outcome.code})")
    elif outcome.decision == "defer":
        fb.status = C.PENDING_CONFIRMATION
    else:
        _apply(ctx, session, fb, fa, outcome, run_id, cls, src)
    _emit(ctx, "feedback", id=fb.id, status=fb.status)
    session.commit()
    return feedback_detail(ctx, session, fb.id)


def _apply(ctx: AppContext, session: Session, fb: FeedbackRecord, fa: FeedbackAnalysis, outcome: ValidationOutcome, run_id: str,
           cls: SemanticClass | None, src: FeedbackSource | None) -> None:
    cfg, actor = ctx.vcfg, fb.source_id
    cond, obs, beh = fa.condition, fa.observation, fa.behavior
    fb.status = C.APPROVED
    if cls is not None and cls.status == C.CLASS_PENDING:
        ctx.classes.activate(session, cls, actor, f"feedback {fid(fb.id)} approved ({outcome.code})")
        audit(session, actor, "class.activated", "class", cls.id, f"{cls.code} '{cls.name}' activated by approved feedback {fid(fb.id)}", feedback_id=fb.id)
    content = (f"In {cond}, {obs.replace('_', ' ')} should be handled with '{beh.replace('_', ' ')}' "
               f"(approved from {fid(fb.id)}: \"{fb.text[:140]}\")")
    mem = ctx.memory.add_validated_observation(session, cond, obs, beh, content, outcome.reason, cls.id if cls else None, fb.id)
    for mid in outcome.supersede_memory_ids:
        old = session.get(AgentMemory, mid)
        if old is not None:
            old.status, old.superseded_by_id = C.MEM_SUPERSEDED, mem.id
    parent = ctx.policies.active(session)
    candidate, summary = ctx.policies.candidate(parent.policy, {"condition": cond, "observation": obs, "behavior": beh, "memory_id": mem.id, "feedback_id": fb.id})
    newv = ctx.policies.activate_version(session, candidate, f"{fid(fb.id)}: {outcome.reason}", fb.id, actor, summary)
    mem.policy_version_id = newv.id
    fb.memory_id, fb.policy_version_id = mem.id, newv.id
    audit(session, actor, "policy.activated", "policy", newv.id, f"policy v{newv.version} activated: {summary}", {"parent": parent.version, "memory_id": mem.id}, feedback_id=fb.id)
    for cid in outcome.confirming_feedback_ids:        # peers that jointly provided the independent confirmations
        peer = session.get(FeedbackRecord, cid)
        if peer is not None and peer.status == C.PENDING_CONFIRMATION:
            peer.status, peer.memory_id, peer.policy_version_id, peer.decision = C.MEMORY_UPDATED, mem.id, newv.id, "approve"
            peer.decision_code, peer.decision_reason, peer.decided_at = "confirmed_with", f"Independent confirmation that enabled approval of {fid(fb.id)}", utcnow()
            mem.support_count += 1
            psrc = session.get(FeedbackSource, peer.source_id)
            if psrc is not None:
                psrc.approved_count += 1
    # ---- regression (step 12/13) ----
    reg = run_regression(ctx.tasks, ctx.foundation, parent.policy, newv.policy, cfg)
    rr = RegressionRun(feedback_id=fb.id, policy_version_id=newv.id, baseline_policy_version_id=parent.id, tasks_total=reg.tasks_total,
                       success_before=reg.success_before, success_after=reg.success_after, drop=reg.drop, max_drop=reg.max_drop,
                       regressed_tasks=reg.regressed_tasks, fixed_tasks=reg.fixed_tasks, safety_regressions=reg.safety_regressions,
                       regression_detected=reg.regression_detected, duration_ms=reg.duration_ms)
    session.add(rr)
    msg = (f"{reg.tasks_total} tasks: success {reg.success_before:.0%} -> {reg.success_after:.0%} (drop {reg.drop:+.1%}, limit {reg.max_drop:.0%}); "
           f"regressed {len(reg.regressed_tasks)}, fixed {len(reg.fixed_tasks)}, safety regressions {reg.safety_regressions}.")
    audit(session, "regression", "regression.run", "policy", newv.id, f"v{newv.version}: {msg}", {"regressed": reg.regressed_tasks, "fixed": reg.fixed_tasks}, feedback_id=fb.id)
    if reg.regression_detected and cfg.rollback_enabled:
        rr.rolled_back = True
        session.add(ValidationResult(feedback_id=fb.id, run_id=run_id, stage="regression", stage_order=len(outcome.stages) + 1, status="failed",
                                     score=reg.success_after, message="Regression detected -> automatic rollback. " + msg, details=asdict(reg)))
        _rollback_internal(ctx, session, newv, f"automatic rollback: regression after {fid(fb.id)} ({msg})", "regression")
        fb.status = C.ROLLED_BACK
        if src is not None:
            src.rejected_count += 1
    else:
        status = "failed" if reg.regression_detected else "passed"
        note = " Regression detected but automatic rollback is disabled in this configuration." if reg.regression_detected else ""
        session.add(ValidationResult(feedback_id=fb.id, run_id=run_id, stage="regression", stage_order=len(outcome.stages) + 1, status=status,
                                     score=reg.success_after, message=msg + note, details=asdict(reg)))
        fb.status = C.MEMORY_UPDATED
        if src is not None:
            src.approved_count += 1
        audit(session, "system", "memory.updated", "memory", mem.id, f"memory #{mem.id} active; policy v{newv.version} in force", {"class": cls.code if cls else None}, feedback_id=fb.id)


def _rollback_internal(ctx: AppContext, session: Session, version: PolicyVersion, reason: str, actor: str) -> dict:
    parent = ctx.policies.rollback_version(session, version, reason)
    mems = session.execute(select(AgentMemory).where(AgentMemory.policy_version_id == version.id)).scalars().all()
    restored = []
    for m in mems:
        m.status = C.MEM_ROLLED_BACK
        for old in session.execute(select(AgentMemory).where(AgentMemory.superseded_by_id == m.id, AgentMemory.status == C.MEM_SUPERSEDED)).scalars():
            old.status, old.superseded_by_id = C.MEM_ACTIVE, None
            restored.append(old.id)
    for f in session.execute(select(FeedbackRecord).where(FeedbackRecord.policy_version_id == version.id)).scalars():
        if f.status in (C.MEMORY_UPDATED, C.APPROVED):
            f.status, f.rolled_back = C.ROLLED_BACK, True
            audit(session, actor, "feedback.rolled_back", "feedback", f.id, f"{fid(f.id)} rolled back with policy v{version.version}", feedback_id=f.id)
        c = session.get(SemanticClass, f.class_id) if f.class_id else None
        if c is not None and c.status == C.CLASS_ACTIVE and c.source_feedback_id == f.id:
            ctx.classes.deprecate(session, c, actor, "update rolled back")
    audit(session, actor, "policy.rolled_back", "policy", version.id, f"policy v{version.version} rolled back -> v{parent.version} active. {reason}",
          {"memories_rolled_back": [m.id for m in mems], "memories_restored": restored})
    _emit(ctx, "policy", action="rollback", rolled_back=version.version, active=parent.version)
    return {"rolled_back_version": version.version, "active_version": parent.version, "memories_rolled_back": [m.id for m in mems], "memories_restored": restored}


def rollback_policy(ctx: AppContext, session: Session, version_id: int | None, actor: str, reason: str) -> dict:
    target = session.get(PolicyVersion, version_id) if version_id else ctx.policies.active(session)
    if target is None:
        raise LookupError(f"policy version {version_id} not found")
    res = _rollback_internal(ctx, session, target, f"manual rollback by {actor}: {reason}", actor)
    session.commit()
    return res


def process_structured_update(ctx: AppContext, session: Session, condition: str, observation: str, behavior: str, reason: str, source_id: str,
                              class_code: str | None = None) -> dict:
    """Manual memory update: goes through the SAME validation pipeline (no back door)."""
    src = session.get(FeedbackSource, source_id)
    if src is None:
        raise LookupError(f"unknown feedback source '{source_id}'")
    cond = C.normalize_condition(condition)
    if observation not in C.OBSERVATIONS or behavior not in C.BEHAVIORS:
        raise ValueError("observation/behavior must be one of the allowed vocabulary values")
    fb = FeedbackRecord(text=f"[structured update] {cond} / {observation} -> {behavior}. {reason}", source_id=source_id, status=C.SUBMITTED, origin="manual_structured")
    session.add(fb)
    session.flush()
    cls = ctx.classes.by_code(session, class_code) if class_code else None
    match = ClassMatch(matched_class_id=cls.id, matched_code=cls.code, score=1.0, note="class selected explicitly by the operator") if cls else ClassMatch(note="no class selected")
    fa = FeedbackAnalysis(feedback_id=fb.id, backend="manual_structured", model_name="manual", status="ok", attempts=1, latency_ms=0.0, intent="correction",
                          condition=cond, observation=observation, behavior=behavior, memory_key=C.memory_key(cond, observation, behavior),
                          matched_class_id=cls.id if cls else None, match_score=match.score, match_note=match.note,
                          parsed={"_class_match": _match_to_dict(match), "origin": "manual_structured"})
    contras = ctx.memory.contradictions(session, cond, observation, behavior) if cond else []
    fa.conflict_flag = bool(contras)
    session.add(fa)
    fb.class_id = cls.id if cls else None
    fb.status = C.CLASS_MATCHED if cls else C.ANALYZED
    audit(session, source_id, "feedback.submitted", "feedback", fb.id, f"{fid(fb.id)} structured update submitted by {source_id}", feedback_id=fb.id)
    session.commit()
    return validate_and_apply(ctx, session, fb.id)


# ------------------------------------------------------------------------------------------------ views
def structured_result(fb: FeedbackRecord, fa: FeedbackAnalysis | None, cls: SemanticClass | None) -> dict | None:
    if fa is None or fa.status != "ok":
        return None
    m = (fa.parsed or {}).get("_class_match") or {}
    proposed = None
    matched = None
    if cls is not None:
        info = {"class_id": cls.code, "class_name": cls.name, "description": cls.description}
        if cls.source_feedback_id == fb.id and fa.proposed_class_name:
            proposed = info
        else:
            matched = info
    return {"feedback_id": fid(fb.id), "original_feedback": fb.text, "intent": fa.intent, "matched_class": matched, "proposed_class": proposed,
            "duplicate_of": m.get("matched_code") if m.get("duplicate_of_id") else None,
            "confidence": fa.llm_confidence, "confidence_note": "LLM self-reported; recorded but never used as evidence",
            "requires_validation": True,
            "proposed_memory_update": {"condition": fa.condition, "observation": fa.observation, "recommended_behavior": fa.behavior}}


def feedback_detail(ctx: AppContext, session: Session, feedback_id: int) -> dict:
    fb = _get_fb(session, feedback_id)
    fa = _latest_analysis(session, fb.id)
    cls = session.get(SemanticClass, fb.class_id) if fb.class_id else None
    last_run = session.execute(select(ValidationResult.run_id).where(ValidationResult.feedback_id == fb.id).order_by(ValidationResult.id.desc()).limit(1)).scalar()
    stages = [to_dict(v) for v in session.execute(select(ValidationResult).where(ValidationResult.feedback_id == fb.id, ValidationResult.run_id == last_run)
                                                  .order_by(ValidationResult.stage_order)).scalars()] if last_run else []
    trust = session.execute(select(TrustScore).where(TrustScore.feedback_id == fb.id).order_by(TrustScore.id.desc()).limit(1)).scalar_one_or_none()
    reg = session.execute(select(RegressionRun).where(RegressionRun.feedback_id == fb.id).order_by(RegressionRun.id.desc()).limit(1)).scalar_one_or_none()
    prop = session.execute(select(ClassProposal).where(ClassProposal.feedback_id == fb.id).order_by(ClassProposal.id.desc()).limit(1)).scalar_one_or_none()
    trail = session.execute(select(AuditLog).where(AuditLog.feedback_id == fb.id).order_by(AuditLog.id)).scalars().all()
    analysis = None
    if fa is not None:
        analysis = to_dict(fa)
        analysis["parsed"] = {k: v for k, v in (fa.parsed or {}).items() if k != "_class_match"}
        analysis["class_match"] = (fa.parsed or {}).get("_class_match")
        analysis["real_ollama"] = fa.backend == "ollama"
    rec = to_dict(fb)
    rec["public_id"] = fid(fb.id)
    return {"feedback": rec, "analysis": analysis, "structured_result": structured_result(fb, fa, cls),
            "semantic_class": {k: v for k, v in to_dict(cls).items() if k in ("id", "code", "name", "description", "status", "version")} if cls else None,
            "proposal": to_dict(prop) if prop else None, "validation_stages": stages, "trust": to_dict(trust) if trust else None,
            "regression": to_dict(reg) if reg else None,
            "timeline": [{"ts": a.ts.isoformat() + "Z", "action": a.action, "message": a.message} for a in trail]}
