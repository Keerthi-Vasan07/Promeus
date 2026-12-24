"""AI agent: receives edge inference, retrieves memory, applies the versioned policy through the frozen foundation model,
executes the selected tools, and records the decision with its reasoning summary."""
from __future__ import annotations

import threading
import time

from sqlalchemy.orm import Session

from backend.agent.foundation import DecisionRequest, FoundationModel
from backend.agent.tools import run_tool
from backend.database.models import AgentDecision, SensorEvent
from backend.memory.manager import MemoryManager
from backend.memory.policy import PolicyManager


def request_from_event(ev: SensorEvent, persistence: int = 0) -> DecisionRequest:
    return DecisionRequest(ev.edge_label, ev.anomaly_prob, ev.edge_confidence, ev.features, ev.operating_condition, ev.rpm,
                           ev.rpm_trend, ev.temperature_c, ev.samples, persistence)


class Agent:
    def __init__(self, foundation: FoundationModel, memory: MemoryManager, policies: PolicyManager):
        self.foundation, self.memory, self.policies = foundation, memory, policies
        self._persist = {"condition": None, "count": 0}
        self._lock = threading.Lock()

    def _persistence(self, ev: SensorEvent) -> int:
        if ev.edge_label == "anomaly" and ev.operating_condition == self._persist["condition"]:
            self._persist["count"] += 1
        elif ev.edge_label == "anomaly":
            self._persist = {"condition": ev.operating_condition, "count": 1}
        else:
            self._persist = {"condition": ev.operating_condition, "count": 0}
        return self._persist["count"] - 1          # windows already observed before this one

    def decide(self, session: Session, ev: SensorEvent, persist: bool = True) -> dict:
        t0 = time.perf_counter()
        policy = self.policies.active(session)
        with self._lock:
            persistence = self._persistence(ev)
        req = request_from_event(ev, persistence)
        memories = self.memory.retrieve(session, ev.operating_condition, f"{ev.operating_condition} {ev.edge_label} vibration")
        out = self.foundation.reason(req, policy.policy, memories)
        tool_results = {name: run_tool(name, req) for name in out.tools}
        llm_expl = self.foundation.explain(req, out, memories)
        latency = (time.perf_counter() - t0) * 1000
        row = AgentDecision(sensor_event_id=ev.id, policy_version_id=policy.id, operating_condition=ev.operating_condition,
                            edge_label=ev.edge_label, action=out.action, severity=out.severity, explanation=out.explanation,
                            llm_explanation=llm_expl, tools=out.tools, tool_results=tool_results,
                            retrieved_memory_ids=[m["id"] for m in memories], applied_rule_ids=out.applied_rule_ids,
                            foundation_backend=self.foundation.backend, latency_ms=latency)
        if persist:
            session.add(row)
            session.flush()
            self.memory.record_short_term(session, ev.operating_condition, f"{ev.operating_condition}: edge={ev.edge_label} -> {out.action}")
        return {"id": row.id, "action": out.action, "severity": out.severity, "explanation": out.explanation, "llm_explanation": llm_expl,
                "tools": out.tools, "tool_results": tool_results, "retrieved_memories": memories, "applied_rule_ids": out.applied_rule_ids,
                "policy_version": policy.version, "operating_condition": ev.operating_condition, "edge_label": ev.edge_label,
                "latency_ms": round(latency, 3), "foundation_backend": self.foundation.backend, "safety_override": out.safety_override}
