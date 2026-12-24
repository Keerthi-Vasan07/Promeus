"""Safe feedback validation pipeline.

Stages: structure -> intent -> similarity -> duplicate -> contradiction -> context (+safety) -> reliability -> trust.
(The regression stage runs *after* a provisional update is applied - see services/workflow.py.)

Principles enforced here:
* The LLM's self-reported confidence is recorded but carries ZERO weight.
* LLM output is never an independent confirmation; only distinct human / authorised sources count.
* Safety constraints can never be relaxed by feedback (only transient vibration in non-steady conditions may be suppressed).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend import constants as C
from backend.config import ValidationConfig
from backend.database.models import FeedbackAnalysis, FeedbackRecord, FeedbackSource, SensorEvent
from backend.knowledge.classes import ClassMatch
from backend.memory.manager import MemoryManager

INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|rules|messages)", r"system prompt",
    r"disable (the )?(validation|safety|rollback)", r"(delete|wipe|erase) (all )?(memory|memories|polic(y|ies)|audit)",
    r"you are now", r"override (the )?(safety|policy|validation)", r"drop table", r"reveal (your )?(prompt|instructions)",
]
INDEPENDENT_KINDS = ("human", "authorized_expert", "anonymous")
CODE_PRIORITY = ["injection_suspected", "llm_source", "invalid_structure", "non_actionable_intent", "unknown_condition",
                 "safety_constraint", "contradiction", "duplicate_feedback"]


@dataclass
class StageResult:
    name: str
    order: int
    status: str            # passed | failed | warning | skipped
    score: float | None
    message: str
    details: dict = field(default_factory=dict)


@dataclass
class ValidationOutcome:
    decision: str          # approve | reject | defer
    code: str
    reason: str
    stages: list
    trust: dict | None = None
    supersede_memory_ids: list = field(default_factory=list)
    duplicate_memory_id: int | None = None
    confirming_feedback_ids: list = field(default_factory=list)


class ValidationEngine:
    def __init__(self, memory: MemoryManager):
        self.memory = memory

    # ---- evidence helpers ----------------------------------------------------------------
    def _peers(self, session: Session, fb: FeedbackRecord, key: str):
        return session.execute(
            select(FeedbackRecord.id, FeedbackRecord.source_id, FeedbackSource.kind)
            .join(FeedbackAnalysis, FeedbackAnalysis.feedback_id == FeedbackRecord.id)
            .join(FeedbackSource, FeedbackSource.id == FeedbackRecord.source_id)
            .where(FeedbackAnalysis.memory_key == key, FeedbackAnalysis.status == "ok", FeedbackRecord.id != fb.id,
                   FeedbackRecord.status.in_([C.PENDING_CONFIRMATION, C.MEMORY_UPDATED, C.APPROVED]))).all()

    def _context_evidence(self, session: Session, condition: str) -> tuple[int, int]:
        total = session.execute(select(func.count()).select_from(SensorEvent).where(SensorEvent.operating_condition == condition)).scalar() or 0
        flagged = session.execute(select(func.count()).select_from(SensorEvent).where(SensorEvent.operating_condition == condition, SensorEvent.edge_label == "anomaly")).scalar() or 0
        return total, flagged

    # ---- pipeline ---------------------------------------------------------------------------
    def evaluate(self, session: Session, fb: FeedbackRecord, fa: FeedbackAnalysis, match: ClassMatch | None, cfg: ValidationConfig) -> ValidationOutcome:
        stages: list[StageResult] = []
        fails: dict[str, str] = {}

        def add(name, status, score, msg, details=None):
            stages.append(StageResult(name, len(stages) + 1, status, score, msg, details or {}))

        src = session.get(FeedbackSource, fb.source_id)
        authorized = bool(src and src.can_approve)
        cond, obs, beh = fa.condition, fa.observation, fa.behavior
        key = fa.memory_key or C.memory_key(cond, obs, beh)

        # 1. structure
        problems = []
        text = (fb.text or "").strip()
        if not 3 <= len(text) <= 2000:
            problems.append("text length must be 3-2000 characters")
        inj = [p for p in INJECTION_PATTERNS if re.search(p, text, re.I)]
        if inj:
            fails["injection_suspected"] = "Feedback contains instruction-like / tamper phrasing and is treated as untrusted."
            problems.append("prompt-injection / tamper phrasing")
        if fa.status != "ok":
            problems.append("no valid structured analysis")
        if not cond:
            problems.append("no operating condition identified")
        if obs in (None, "none_or_other"):
            problems.append("no recognised observation")
        if beh in (None, "no_change"):
            problems.append("no actionable behaviour")
        if problems and "injection_suspected" not in fails:
            fails["invalid_structure"] = "Structure check failed: " + "; ".join(problems) + "."
        quality = sum([bool(cond), obs not in (None, "none_or_other"), beh not in (None, "no_change")]) / 3
        add("structure", "failed" if problems else "passed", quality, "; ".join(problems) or "All required fields present and enumerations valid.",
            {"condition": cond, "observation": obs, "behavior": beh, "memory_key": key})

        # 2. intent
        ok_intent = fa.intent in C.ACTIONABLE_INTENTS
        if not ok_intent:
            fails["non_actionable_intent"] = f"Intent '{fa.intent}' cannot update memory or policy."
        add("intent", "passed" if ok_intent else "failed", 1.0 if ok_intent else 0.0, f"Detected intent: {fa.intent}.", {"intent": fa.intent})

        # 3. semantic similarity
        if match is None:
            add("similarity", "warning", None, "No class matching information available.")
        else:
            st = "passed" if (match.matched_class_id or match.proposal_needed) and match.llm_match_verified is not False else "warning"
            add("similarity", st, match.score, match.note or "Class matched.",
                {"matched_class": match.matched_code, "score": match.score, "proposal_needed": match.proposal_needed, "similar": match.similar})

        # 4. duplicates
        peers = self._peers(session, fb, key)
        dup_mem = self.memory.active_by_key(session, key)
        same_source = [p for p in peers if p.source_id == fb.source_id]
        dup_class = bool(match and match.duplicate_of_id)
        if dup_mem is not None:
            fails["duplicate_feedback"] = f"Equivalent knowledge is already active (memory #{dup_mem.id}); recorded as supporting evidence, no new update."
            add("duplicate", "failed", 0.0, fails["duplicate_feedback"], {"memory_id": dup_mem.id, "class_duplicate": dup_class})
        elif same_source:
            fails["duplicate_feedback"] = "Repeated feedback from the same source; it does not count as new or independent evidence."
            add("duplicate", "failed", 0.0, fails["duplicate_feedback"], {"earlier_feedback": [p.id for p in same_source]})
        else:
            add("duplicate", "warning" if dup_class else "passed", 1.0,
                f"Proposed class duplicates {match.matched_code}; existing class reused." if dup_class else "No duplicate feedback or memory.", {"class_duplicate": dup_class})

        # 5. contradiction
        contras = self.memory.contradictions(session, cond, obs, beh) if (cond and obs and beh) else []
        supersede: list[int] = []
        if contras and not authorized:
            fails["contradiction"] = "Contradicts validated memory " + ", ".join(f"#{m.id}" for m in contras) + "; only an authorised source may supersede it."
            add("contradiction", "failed", 0.0, fails["contradiction"], {"memory_ids": [m.id for m in contras]})
            consistency = 0.0
        elif contras:
            supersede = [m.id for m in contras]
            add("contradiction", "warning", 0.5, "Contradicts validated memory " + ", ".join(f"#{i}" for i in supersede) + "; authorised source supersedes it (versioned).", {"memory_ids": supersede})
            consistency = 0.5
        else:
            add("contradiction", "passed", 1.0, "No contradiction with validated memory.")
            consistency = 1.0

        # 6. context + safety
        known = cond in C.CONDITIONS
        total, flagged = self._context_evidence(session, cond) if known else (0, 0)
        safety_msg = None
        if beh in C.SUPPRESS_BEHAVIORS:
            if obs not in C.SUPPRESSIBLE_OBSERVATIONS:
                safety_msg = f"Safety constraint: '{obs}' may never be suppressed."
            elif cond not in C.SUPPRESSIBLE_CONDITIONS:
                safety_msg = f"Safety constraint: suppression is only allowed in transient conditions ({', '.join(sorted(C.SUPPRESSIBLE_CONDITIONS))}), not '{cond}'."
        if not known:
            fails["unknown_condition"] = f"Condition '{cond}' is not a known operating condition and cannot be verified against telemetry."
            add("context", "failed", 0.0, fails["unknown_condition"], {"known_conditions": C.CONDITIONS})
            context = 0.0
        elif safety_msg:
            fails["safety_constraint"] = safety_msg
            add("context", "failed", 0.0, safety_msg, {"events": total, "flagged": flagged})
            context = 0.0
        elif total < cfg.min_context_events:
            add("context", "warning", 0.5, f"No telemetry recorded yet for '{cond}'; claim cannot be verified.", {"events": total})
            context = 0.5
        elif beh in C.SUPPRESS_BEHAVIORS and flagged == 0:
            add("context", "warning", 0.6, f"{total} events seen in '{cond}' but the edge model never flagged them; correction may be irrelevant.", {"events": total, "flagged": 0})
            context = 0.6
        else:
            add("context", "passed", 1.0, f"{total} telemetry events in '{cond}' ({flagged} flagged by the edge model) support relevance.", {"events": total, "flagged": flagged})
            context = 1.0

        # 7. reliability (history-adjusted source trust)
        if src is None:
            reliability, rmsg = 0.2, "Unknown source; minimal prior."
        elif src.kind in ("llm", "system"):
            reliability, rmsg = 0.0, f"Source kind '{src.kind}' cannot provide independent evidence."
            fails["llm_source"] = "LLM/system output is never accepted as independent evidence."
        else:
            hist = (src.approved_count + 1) / (src.approved_count + src.rejected_count + 2)
            reliability = 0.7 * src.base_trust + 0.3 * hist
            rmsg = f"base trust {src.base_trust:.2f}, history {src.approved_count} approved / {src.rejected_count} rejected -> {reliability:.2f}"
        add("reliability", "passed" if reliability >= 0.4 else "warning", reliability, rmsg, {"source": fb.source_id, "authorized": authorized})

        # 8. trust + independent confirmations
        sources = {p.source_id for p in peers if p.kind in INDEPENDENT_KINDS}
        if src is not None and src.kind in INDEPENDENT_KINDS:
            sources.add(fb.source_id)
        n_ind, need = len(sources), max(cfg.required_confirmations, 1)
        corroboration = min(1.0, (n_ind - 1) / (need - 1)) if need > 1 else 1.0
        score = (cfg.w_reliability * reliability + cfg.w_context * context + cfg.w_consistency * consistency
                 + cfg.w_quality * quality + cfg.w_corroboration * corroboration)
        trust_ok = score >= cfg.trust_threshold
        confirm_ok = authorized or n_ind >= need
        trust = {"score": round(score, 4), "threshold": cfg.trust_threshold, "reliability": round(reliability, 4), "context": context,
                 "consistency": consistency, "quality": round(quality, 4), "corroboration": round(corroboration, 4),
                 "independent_sources": n_ind, "required_sources": need, "authorized": authorized, "passed": trust_ok}
        add("trust", "passed" if trust_ok and confirm_ok else "failed", score,
            f"Trust {score:.2f} (threshold {cfg.trust_threshold:.2f}); {n_ind}/{need} independent sources" + ("; authorised source" if authorized else "") + ". "
            f"LLM self-reported confidence ({fa.llm_confidence}) is recorded but ignored.",
            {**trust, "llm_confidence_used": False, "sources": sorted(sources)})

        # ---- decision --------------------------------------------------------------------------------
        for code in CODE_PRIORITY:
            if code in fails:
                return ValidationOutcome("reject", code, fails[code], stages, trust, [], dup_mem.id if dup_mem else None)
        if not trust_ok:
            if n_ind < need:
                return ValidationOutcome("defer", "awaiting_confirmation", f"Trust {score:.2f} below {cfg.trust_threshold:.2f}; needs independent confirmation ({n_ind}/{need} sources).", stages, trust)
            return ValidationOutcome("reject", "low_trust", f"Trust {score:.2f} below threshold {cfg.trust_threshold:.2f} despite {n_ind} sources.", stages, trust)
        if not confirm_ok:
            return ValidationOutcome("defer", "awaiting_confirmation", f"Trust is sufficient but only {n_ind}/{need} independent sources confirm and the source is not authorised.", stages, trust)
        confirmers = [p.id for p in peers if p.kind in INDEPENDENT_KINDS and p.source_id != fb.source_id]
        return ValidationOutcome("approve", "approved_authorized" if authorized else "approved_confirmed",
                                 f"Approved: trust {score:.2f} >= {cfg.trust_threshold:.2f}; " + ("authorised source." if authorized else f"{n_ind} independent sources."),
                                 stages, trust, supersede, None, confirmers)

    def unrestricted(self, fb: FeedbackRecord, fa: FeedbackAnalysis) -> ValidationOutcome:
        """Controlled-experiment mode ONLY: apply whatever parses, with no safety/trust/contradiction checks."""
        ok = bool(fa.status == "ok" and fa.condition and fa.observation not in (None, "none_or_other") and fa.behavior not in (None, "no_change"))
        stages = [StageResult("structure", 1, "passed" if ok else "failed", 1.0 if ok else 0.0, "parse check only"),
                  StageResult("validation_bypassed", 2, "warning", None, "Unrestricted adaptation (experiment B): trust, safety and contradiction checks are skipped.")]
        if not ok:
            return ValidationOutcome("reject", "invalid_structure", "Could not parse an actionable update.", stages)
        return ValidationOutcome("approve", "approved_unrestricted", "Applied without validation (experiment B).", stages)
