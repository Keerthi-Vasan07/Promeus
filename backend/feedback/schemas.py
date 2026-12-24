"""Schema of the structured output we require from the feedback LLM (validated with Pydantic)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.constants import BEHAVIORS, INTENTS, OBSERVATIONS

Intent = Literal["correction", "clarification", "new_knowledge", "question", "other"]
Observation = Literal["temporary_high_vibration", "sustained_high_vibration", "high_vibration_spikes", "elevated_temperature", "none_or_other"]
Behavior = Literal["observe_before_fault_classification", "continue_monitoring", "flag_fault", "escalate_to_operator", "no_change"]


class LLMFeedbackAnalysis(BaseModel):
    model_config = ConfigDict(extra="ignore")
    intent: Intent
    condition: str = ""
    observation: Observation = "none_or_other"
    recommended_behavior: Behavior = "no_change"
    summary: str = ""
    matched_class_code: str = ""
    proposes_new_class: bool = False
    new_class_name: str = ""
    new_class_description: str = ""
    parent_class_code: str = ""
    possible_duplicate_class_code: str = ""
    conflicts_with_existing: bool = False
    conflict_description: str = ""
    confidence: float = Field(0.0, ge=0.0, le=1.0)

    @field_validator("condition", "summary", "matched_class_code", "new_class_name", "new_class_description",
                     "parent_class_code", "possible_duplicate_class_code", "conflict_description", mode="before")
    @classmethod
    def _none_to_empty(cls, v):
        if v is None:
            return ""
        if isinstance(v, str) and v.strip().lower() in ("none", "null", "n/a"):
            return ""
        return v.strip() if isinstance(v, str) else v


def json_schema() -> dict:
    """Flat hand-written JSON Schema (portable across Ollama / llama.cpp grammar-constrained decoding)."""
    s = {"type": "string"}
    return {
        "type": "object",
        "properties": {
            "intent": {"type": "string", "enum": INTENTS},
            "condition": {"type": "string"},
            "observation": {"type": "string", "enum": OBSERVATIONS},
            "recommended_behavior": {"type": "string", "enum": BEHAVIORS},
            "summary": s, "matched_class_code": s,
            "proposes_new_class": {"type": "boolean"},
            "new_class_name": s, "new_class_description": s, "parent_class_code": s,
            "possible_duplicate_class_code": s,
            "conflicts_with_existing": {"type": "boolean"}, "conflict_description": s,
            "confidence": {"type": "number"},
        },
        "required": ["intent", "condition", "observation", "recommended_behavior", "summary", "matched_class_code",
                     "proposes_new_class", "new_class_name", "new_class_description", "parent_class_code",
                     "possible_duplicate_class_code", "conflicts_with_existing", "conflict_description", "confidence"],
    }
