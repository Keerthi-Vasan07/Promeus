"""Shared vocabularies and lifecycle constants (single source of truth)."""
from __future__ import annotations

import re

# ---- Feedback lifecycle -------------------------------------------------
SUBMITTED = "SUBMITTED"
ANALYSIS_PENDING = "ANALYSIS_PENDING"      # Ollama unavailable / malformed output
ANALYZED = "ANALYZED"
CLASS_MATCHED = "CLASS_MATCHED"
CLASS_PROPOSED = "CLASS_PROPOSED"
VALIDATING = "VALIDATING"
PENDING_CONFIRMATION = "PENDING_CONFIRMATION"   # valid, but needs more independent evidence
APPROVED = "APPROVED"
REJECTED = "REJECTED"
MEMORY_UPDATED = "MEMORY_UPDATED"
ROLLED_BACK = "ROLLED_BACK"

PENDING_STATES = {SUBMITTED, ANALYSIS_PENDING, ANALYZED, CLASS_MATCHED, CLASS_PROPOSED, VALIDATING, PENDING_CONFIRMATION}
LIFECYCLE = [SUBMITTED, ANALYZED, "CLASS_MATCHED / CLASS_PROPOSED", VALIDATING, "APPROVED / REJECTED", MEMORY_UPDATED]

# ---- Semantic classes -----------------------------------------------------
CLASS_PENDING, CLASS_ACTIVE, CLASS_REJECTED, CLASS_MERGED, CLASS_DEPRECATED = "pending", "active", "rejected", "merged", "deprecated"

# ---- Memory ---------------------------------------------------------------
MEM_SHORT, MEM_LONG, MEM_OBS, MEM_SEMANTIC = "short_term", "long_term", "validated_observation", "semantic_knowledge"
MEM_ACTIVE, MEM_SUPERSEDED, MEM_ROLLED_BACK = "active", "superseded", "rolled_back"

# ---- Operating conditions / observations / behaviours -----------------------
CONDITIONS = ["motor_startup", "motor_shutdown", "steady_state", "high_load"]
OBSERVATIONS = ["temporary_high_vibration", "sustained_high_vibration", "high_vibration_spikes", "elevated_temperature", "none_or_other"]
BEHAVIORS = ["observe_before_fault_classification", "continue_monitoring", "flag_fault", "escalate_to_operator", "no_change"]
INTENTS = ["correction", "clarification", "new_knowledge", "question", "other"]
ACTIONABLE_INTENTS = {"correction", "clarification", "new_knowledge"}

SUPPRESS_BEHAVIORS = {"observe_before_fault_classification", "continue_monitoring"}
ALERT_BEHAVIORS = {"flag_fault", "escalate_to_operator"}
OBS_FAMILY = {
    "temporary_high_vibration": "vibration",
    "sustained_high_vibration": "vibration",
    "high_vibration_spikes": "vibration",
    "elevated_temperature": "thermal",
}
# Safety constraints: only transient vibration in non-steady conditions may ever be "suppressed".
SUPPRESSIBLE_OBSERVATIONS = {"temporary_high_vibration"}
SUPPRESSIBLE_CONDITIONS = {"motor_startup", "motor_shutdown", "high_load"}

ACTIONS = ["continue_monitoring", "observe_before_fault_classification", "flag_fault", "escalate_to_operator"]

CONDITION_ALIASES = {
    "motor_startup": ["startup", "start-up", "start up", "starting", "spin-up", "spin up", "motor start", "ramp-up", "ramp up", "inrush"],
    "motor_shutdown": ["shutdown", "shut-down", "shut down", "spin-down", "spin down", "coast", "ramp-down", "stopping"],
    "high_load": ["high load", "heavy load", "full load", "overload", "high-load", "peak load", "load increase"],
    "steady_state": ["steady", "steady-state", "normal operation", "constant speed", "running normally", "nominal"],
}


def normalize_condition(raw: str | None) -> str | None:
    """Map free text such as 'during motor start-up' to a canonical condition key (or a slug)."""
    if not raw:
        return None
    text = raw.strip().lower().replace("_", " ")
    if text.replace(" ", "_") in CONDITIONS:
        return text.replace(" ", "_")
    for key, aliases in CONDITION_ALIASES.items():
        if any(a in text for a in aliases):
            return key
    slug = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return slug or None


def memory_key(condition: str | None, observation: str | None, behavior: str | None) -> str:
    return f"{condition or '?'}|{observation or '?'}|{behavior or '?'}"
