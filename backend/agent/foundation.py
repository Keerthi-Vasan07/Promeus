"""Foundation-model abstraction layer for the AI agent (independent from the feedback-analysis model).

The foundation model is FROZEN: its parameters live in a hashed artifact that feedback can never edit.
Adaptation changes only (a) memory and (b) the versioned *policy* that is passed into `reason`.

* RulesFoundationModel  - deterministic reasoner (default; reproducible regression testing).
* OllamaFoundationModel - same deterministic reasoner for the ACTION, plus a natural-language explanation written by
                          a configurable Ollama model (FOUNDATION_MODEL). The LLM never chooses the action.
"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

from backend.constants import SUPPRESS_BEHAVIORS


@dataclass
class DecisionRequest:
    edge_label: str
    anomaly_prob: float
    confidence: float
    features: dict
    condition: str
    rpm: float
    rpm_trend: float
    temperature_c: float
    samples: list | None = None
    persistence: int = 0          # consecutive anomalous windows in this condition (live agent only)


@dataclass
class DecisionOutput:
    action: str
    severity: str
    explanation: str
    applied_rule_ids: list = field(default_factory=list)
    tools: list = field(default_factory=list)
    safety_override: bool = False


class FoundationModel(ABC):
    backend: str = "unknown"
    model_name: str = "unknown"

    @abstractmethod
    def reason(self, req: DecisionRequest, policy: dict, memories: list[dict]) -> DecisionOutput: ...

    def explain(self, req: DecisionRequest, out: DecisionOutput, memories: list[dict]) -> str | None:
        return None

    @abstractmethod
    def artifact_path(self) -> Path: ...


class RulesFoundationModel(FoundationModel):
    backend = "rules"
    model_name = "promeus-foundation-reasoner-v1"

    def __init__(self, artifact: Path):
        self._artifact = Path(artifact)
        self.params = json.loads(self._artifact.read_text(encoding="utf-8"))

    def artifact_path(self) -> Path:
        return self._artifact

    def reason(self, req: DecisionRequest, policy: dict, memories: list[dict]) -> DecisionOutput:
        p, prefs = self.params, policy.get("tool_preferences", {})
        feats = req.features
        parts = [f"Edge model: {req.edge_label} (confidence {req.confidence:.0%}); inferred condition: {req.condition}."]
        rules: list[str] = []
        safety = False
        if req.edge_label == "normal":
            action, severity = "continue_monitoring", "low"
            tools = prefs.get("default", ["rms_trend_check"])
            parts.append("No anomaly reported; continue routine monitoring.")
        else:
            safety = feats["rms"] > p["safety_rms_g"] or req.temperature_c > p["safety_temp_c"]
            tools = prefs.get(req.condition) or prefs.get("anomaly") or ["spectrum_analysis"]
            rule = None if safety else next((r for r in policy.get("rules", []) if r["condition"] == req.condition and r.get("when_edge_label", "anomaly") in ("anomaly", "any")), None)
            if safety:
                action, severity = "flag_fault", "critical"
                tools = ["temperature_check", "spectrum_analysis", "escalate_to_operator"]
                parts.append("Hard safety limit exceeded (RMS or temperature); policies cannot override this.")
            elif rule:
                beh, rp = rule["behavior"], rule.get("params", {})
                rules.append(rule["rule_id"])
                if beh in SUPPRESS_BEHAVIORS:
                    max_hb = rp.get("max_high_band_ratio", p["transient_max_high_band_ratio"])
                    windows = rp.get("observe_windows", p["default_observe_windows"])
                    if feats["high_band_ratio"] > max_hb:
                        action, severity = "flag_fault", "high"
                        parts.append(f"Rule {rule['rule_id']} not applied: impact-like high-frequency energy ({feats['high_band_ratio']:.2f} > {max_hb}) is inconsistent with a benign transient.")
                    elif req.persistence >= windows:
                        action, severity = "flag_fault", "medium"
                        parts.append(f"Rule {rule['rule_id']}: anomaly persisted for {req.persistence} windows (limit {windows}); escalating to fault.")
                    else:
                        action, severity = beh, "low"
                        parts.append(f"Validated rule {rule['rule_id']} applies ({req.condition}): {beh.replace('_', ' ')} instead of an immediate fault classification.")
                else:
                    action, severity = beh, "high"
                    parts.append(f"Validated rule {rule['rule_id']} requires '{beh}' in {req.condition}.")
            else:
                action = "flag_fault"
                severity = "high" if req.confidence >= p["high_confidence"] else "medium"
                parts.append("No validated policy applies; the edge anomaly is treated as a fault.")
        if memories:
            parts.append("Retrieved memory: " + "; ".join(f"#{m['id']} ({m['score']:.2f})" for m in memories[:3]) + ".")
        return DecisionOutput(action, severity, " ".join(parts), rules, list(dict.fromkeys(tools)), safety)


class OllamaFoundationModel(RulesFoundationModel):
    backend = "ollama"

    def __init__(self, artifact: Path, client):
        super().__init__(artifact)
        self.client = client
        self.model_name = f"rules+ollama:{client.model}"

    def explain(self, req, out, memories) -> str | None:
        try:
            schema = {"type": "object", "properties": {"explanation": {"type": "string"}}, "required": ["explanation"]}
            facts = {"edge_label": req.edge_label, "condition": req.condition, "action": out.action, "severity": out.severity,
                     "rules": out.applied_rule_ids, "memory": [m.get("content") for m in memories[:2]]}
            resp = self.client.generate_json("You explain an industrial monitoring decision in 2 sentences. Do not change the action.",
                                             f"Facts: {json.dumps(facts)}", schema)
            return str(resp.data.get("explanation", ""))[:600] or None
        except Exception:
            return None
