"""Versioned agent policy (rules, instructions, tool preferences, workflow). Adaptation = a new immutable version."""
from __future__ import annotations

import copy

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.constants import SUPPRESS_BEHAVIORS
from backend.database.models import PolicyVersion, to_dict, utcnow

BASELINE_POLICY = {
    "schema": 1,
    "instructions": [
        "Treat the frozen edge model's anomaly label as an input signal, not as ground truth.",
        "Never override hard safety limits (RMS / temperature).",
        "Prefer validated memory when deciding and explaining.",
    ],
    "rules": [],
    "rule_instructions": {},
    "tool_preferences": {"default": ["rms_trend_check"], "anomaly": ["spectrum_analysis", "rpm_trend_check", "escalate_to_operator"]},
    "workflow": {"default": ["retrieve_memory", "apply_policy_rules", "select_tools", "decide", "explain"]},
}

TOOLS_FOR = {
    "observe_before_fault_classification": ["rpm_trend_check", "vibration_decay_check", "spectrum_analysis"],
    "continue_monitoring": ["rms_trend_check", "vibration_decay_check"],
    "flag_fault": ["spectrum_analysis", "temperature_check"],
    "escalate_to_operator": ["spectrum_analysis", "escalate_to_operator"],
}
STEPS_FOR = {
    "observe_before_fault_classification": ["retrieve_memory", "check_transient_signature", "observe_N_windows", "reclassify_if_persistent", "explain"],
    "continue_monitoring": ["retrieve_memory", "check_transient_signature", "continue_monitoring", "explain"],
    "flag_fault": ["retrieve_memory", "flag_fault", "run_spectrum_analysis", "explain"],
    "escalate_to_operator": ["retrieve_memory", "flag_fault", "escalate_to_operator", "explain"],
}


class PolicyManager:
    def ensure_baseline(self, session: Session) -> PolicyVersion:
        v = session.execute(select(PolicyVersion).where(PolicyVersion.version == 1)).scalar_one_or_none()
        if v is None:
            v = PolicyVersion(version=1, parent_id=None, status="active", policy=copy.deepcopy(BASELINE_POLICY),
                              reason="Baseline policy (no feedback-derived rules).", change_summary="baseline", created_by="system")
            session.add(v)
            session.flush()
        return v

    def active(self, session: Session) -> PolicyVersion:
        v = session.execute(select(PolicyVersion).where(PolicyVersion.status == "active").order_by(PolicyVersion.version.desc()).limit(1)).scalar_one_or_none()
        return v or self.ensure_baseline(session)

    def candidate(self, base: dict, u: dict) -> tuple[dict, str]:
        pol = copy.deepcopy(base)
        replaced = [r for r in pol["rules"] if r["condition"] == u["condition"] and r["observation"] == u["observation"]]
        for r in replaced:
            pol["rule_instructions"].pop(r["rule_id"], None)
        pol["rules"] = [r for r in pol["rules"] if r not in replaced]
        rid = f"R{u['memory_id']}"
        params = {"observe_windows": 5, "max_high_band_ratio": 0.25} if u["behavior"] in SUPPRESS_BEHAVIORS else {}
        pol["rules"].append({"rule_id": rid, "condition": u["condition"], "observation": u["observation"], "behavior": u["behavior"],
                             "when_edge_label": "anomaly", "params": params, "memory_id": u["memory_id"], "feedback_id": u.get("feedback_id")})
        pol["rule_instructions"][rid] = f"In {u['condition']}, for {u['observation'].replace('_', ' ')}: {u['behavior'].replace('_', ' ')} (validated feedback)."
        pol["tool_preferences"][u["condition"]] = TOOLS_FOR.get(u["behavior"], ["spectrum_analysis"])
        pol["workflow"][u["condition"]] = STEPS_FOR.get(u["behavior"], pol["workflow"]["default"])
        summary = f"rule {rid}: {u['condition']} / {u['observation']} -> {u['behavior']}" + (f" (replaces {', '.join(r['rule_id'] for r in replaced)})" if replaced else "")
        return pol, summary

    def activate_version(self, session: Session, policy: dict, reason: str, feedback_id: int | None, actor: str, summary: str) -> PolicyVersion:
        cur = self.active(session)
        nxt = (session.execute(select(func.max(PolicyVersion.version))).scalar() or 0) + 1
        cur.status = "superseded"
        v = PolicyVersion(version=nxt, parent_id=cur.id, status="active", policy=policy, reason=reason, change_summary=summary,
                          feedback_id=feedback_id, created_by=actor)
        session.add(v)
        session.flush()
        return v

    def rollback_version(self, session: Session, target: PolicyVersion, reason: str) -> PolicyVersion:
        if target.parent_id is None:
            raise ValueError("the baseline policy cannot be rolled back")
        if target.status != "active":
            raise ValueError(f"only the active version can be rolled back (v{target.version} is {target.status})")
        parent = session.get(PolicyVersion, target.parent_id)
        target.status, target.rolled_back_at, target.rollback_reason = "rolled_back", utcnow(), reason
        parent.status = "active"
        return parent

    def versions(self, session: Session) -> list[dict]:
        return [to_dict(v) for v in session.execute(select(PolicyVersion).order_by(PolicyVersion.version.desc())).scalars()]
