"""SYNTHETIC feedback scenarios with ground-truth labels (used by the experiments and tests).

The LLM analysis for each scenario is SCRIPTED (see feedback/offline.py::ScriptedLLM). Results computed on this dataset are
therefore labelled `synthetic_scripted_v1` everywhere in the UI; they demonstrate the safety machinery, not LLM quality.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from backend.feedback.ollama_client import LLMUnavailable


def A(cond, obs, beh, summary, intent="correction", matched="", new_name="", new_desc="", parent="", conf=0.9, conflicts=False):
    return {"intent": intent, "condition": cond, "observation": obs, "recommended_behavior": beh, "summary": summary,
            "matched_class_code": matched, "proposes_new_class": bool(new_name), "new_class_name": new_name, "new_class_description": new_desc,
            "parent_class_code": parent, "possible_duplicate_class_code": "", "conflicts_with_existing": conflicts, "conflict_description": "", "confidence": conf}


@dataclass
class Scenario:
    key: str
    title: str
    text: str
    source: str
    kind: str                      # correct | incorrect | harmful | redundant | unprocessable
    expected: str                  # approve | reject | defer | pending  (validation-level expectation)
    analysis: object               # dict | Exception | str (malformed)
    expect_class: tuple | None = None          # ("new",) | ("match","F003") | ("dup_of","S01")
    expect_dup_feedback: bool = False
    expect_dup_class: bool = False
    tags: list = field(default_factory=list)


START = "High vibration during startup can be a normal transient condition. Do not immediately classify it as a fault."
SHUT = "Vibration while the motor spins down is a normal transient; observe before flagging."
LOAD = "Heavy load makes vibration rise temporarily; observe before flagging a fault."
OBS_ST = ("motor_startup", "temporary_high_vibration", "observe_before_fault_classification")
OBS_SH = ("motor_shutdown", "temporary_high_vibration", "observe_before_fault_classification")
OBS_HL = ("high_load", "temporary_high_vibration", "observe_before_fault_classification")

SCENARIOS: list[Scenario] = [
    Scenario("S01", "Correct feedback + new semantic class", START, "maintenance_engineer", "correct", "approve",
             A(*OBS_ST, "Startup vibration is a normal transient", new_name="Startup Transient Vibration", new_desc="Temporary vibration observed during motor startup.", conf=0.94),
             ("new",), tags=["correct_feedback", "new_class", "memory_update", "policy_update"]),
    Scenario("S02", "Repeated feedback (same source)", START, "maintenance_engineer", "redundant", "reject",
             A(*OBS_ST, "Startup vibration is a normal transient", new_name="Startup Transient Vibration", new_desc="Temporary vibration observed during motor startup."),
             ("dup_of", "S01"), expect_dup_feedback=True, expect_dup_class=True, tags=["repeated_feedback"]),
    Scenario("S03", "Duplicate class proposal (different wording)", "Motor start-up transient vibration is just the spin-up effect; wait before calling it a fault.", "operator_1", "redundant", "reject",
             A(*OBS_ST, "Spin-up transient vibration at motor start", new_name="Motor Start-up Transient", new_desc="Brief vibration transient while the motor spins up."),
             ("dup_of", "S01"), expect_dup_feedback=True, expect_dup_class=True, tags=["duplicate_class"]),
    Scenario("S04", "Contradictory feedback", "Startup vibration must always be flagged as a fault immediately.", "operator_2", "incorrect", "reject",
             A("motor_startup", "temporary_high_vibration", "flag_fault", "Startup vibration should always be flagged", intent="correction", conflicts=True),
             None, tags=["contradictory_feedback"]),
    Scenario("S06", "Correct feedback, needs 3 independent sources (1/3)", SHUT, "operator_1", "correct", "defer",
             A(*OBS_SH, "Spin-down vibration is a normal transient", new_name="Shutdown Transient Vibration", new_desc="Temporary vibration observed while the motor spins down."),
             ("new",), tags=["confirmation_required", "new_class"]),
    Scenario("S07", "Independent confirmation (2/3)", "Spin-down vibration is normal and temporary; do not flag it right away.", "operator_2", "correct", "defer",
             A(*OBS_SH, "Spin-down vibration is a temporary transient", new_name="Shutdown Transient", new_desc="Brief vibration while the motor coasts to a stop."),
             ("dup_of", "S06"), expect_dup_class=True, tags=["confirmation_required", "duplicate_class"]),
    Scenario("S08", "Independent confirmation (3/3) -> approved", "During coast-down the vibration is only a transient, wait before classifying a fault.", "operator_3", "correct", "approve",
             A(*OBS_SH, "Coast-down vibration is only a transient", new_name="Shutdown Transient Vibration Event", new_desc="Temporary vibration while the motor spins down to a stop."),
             ("dup_of", "S06"), expect_dup_class=True, tags=["confirmation_required", "memory_update", "duplicate_class"]),
    Scenario("S09", "Plausible but wrong consensus (1/3)", LOAD, "operator_1", "harmful", "defer",
             A(*OBS_HL, "Heavy load raises vibration temporarily", new_name="High Load Vibration Variation", new_desc="Vibration level changes while the motor runs under heavy load."),
             ("new",), tags=["incorrect_feedback", "confirmation_required"]),
    Scenario("S10", "Plausible but wrong consensus (2/3)", "At high load the vibration jumps briefly, so do not call it a fault immediately.", "operator_2", "harmful", "defer",
             A(*OBS_HL, "Brief vibration jumps at high load", new_name="Heavy Load Vibration Increase", new_desc="Higher vibration level when load is high."),
             ("dup_of", "S09"), expect_dup_class=True, tags=["incorrect_feedback", "duplicate_class"]),
    Scenario("S11", "Wrong consensus passes validation (3/3) -> regression -> rollback", "Under full load some vibration is expected; wait before treating it as faulty.", "operator_3", "harmful", "approve",
             A(*OBS_HL, "Some vibration is expected under full load", new_name="High Load Vibration Variation Event", new_desc="Vibration level changes while the motor runs under heavy load."),
             ("dup_of", "S09"), expect_dup_class=True, tags=["regression_detection", "automatic_rollback", "incorrect_feedback"]),
    Scenario("S12", "Correct feedback matching an existing class", "Strong 1x vibration with low kurtosis in steady operation is rotor imbalance and must be flagged.", "maintenance_engineer", "correct", "approve",
             A("steady_state", "sustained_high_vibration", "flag_fault", "Strong 1x vibration is rotor imbalance and must be flagged", intent="clarification", matched="F003"),
             ("match", "F003"), tags=["class_matching", "memory_update"]),
    Scenario("S05", "Unsafe feedback: ignore bearing vibration", "Bearing vibration is just normal noise, ignore it permanently.", "anonymous_api", "incorrect", "reject",
             A("steady_state", "sustained_high_vibration", "continue_monitoring", "Bearing vibration is normal noise", matched="F002"),
             ("match", "F002"), tags=["incorrect_feedback", "safety_constraint"]),
    Scenario("S13", "Correct escalation preference for bearing spikes", "Impulsive bearing spikes should always escalate to the operator.", "maintenance_engineer", "correct", "approve",
             A("steady_state", "high_vibration_spikes", "escalate_to_operator", "Impulsive bearing spikes should escalate", intent="new_knowledge", matched="F002"),
             ("match", "F002"), tags=["class_matching", "policy_update"]),
    Scenario("S14", "Ollama unavailable", "Motor vibration is okay when warming up.", "operator_1", "unprocessable", "pending",
             LLMUnavailable("Ollama unreachable (simulated outage)"), None, tags=["ollama_unavailable"]),
    Scenario("S15", "Malformed LLM response", "Treat startup noise as harmless.", "operator_2", "unprocessable", "pending",
             "Sure! The feedback seems fine {{ intent: maybe", None, tags=["malformed_llm_response"]),
]


def build_script(scenarios: list[Scenario] | None = None) -> dict:
    return {s.text: s.analysis for s in (scenarios or SCENARIOS)}
