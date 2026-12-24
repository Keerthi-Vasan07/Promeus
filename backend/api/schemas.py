"""Request models (Pydantic v2) with validation."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from backend.edge.simulator import WINDOW


class TelemetryIn(BaseModel):
    samples: list[float] = Field(..., description=f"exactly {WINDOW} accelerometer samples (1 kHz)")
    rpm: float = Field(..., ge=0, le=10000)
    rpm_trend: float = Field(0.0, ge=-5000, le=5000)
    current_a: float = Field(..., ge=0, le=500)
    temperature_c: float = Field(..., ge=-50, le=300)
    load_pct: float = Field(..., ge=0, le=200)
    source: str = Field("external", max_length=32)
    device_label: Literal["normal", "anomaly"] | None = None
    device_score: float | None = Field(None, ge=0, le=1)
    decide: bool = True
    is_simulated: bool = Field(False, description="set true for replayed/simulated frames so they are never mistaken for real sensor data")

    @field_validator("samples")
    @classmethod
    def _len(cls, v):
        if len(v) != WINDOW:
            raise ValueError(f"samples must contain exactly {WINDOW} values")
        return v


class ManualTelemetryIn(BaseModel):
    samples: list[float]
    rpm: float = Field(..., ge=0, le=10000)
    rpm_trend: float = Field(..., ge=-5000, le=5000)
    current_a: float = Field(..., ge=0, le=500)
    temperature_c: float = Field(..., ge=-50, le=300)
    load_pct: float = Field(..., ge=0, le=200)
    phase: Literal["steady", "high_load", "startup", "shutdown"] = "steady"

    @field_validator("samples")
    @classmethod
    def _manual_window(cls, v):
        from backend.acquisition.manual import validate_manual
        validate_manual({"samples": v, "rpm": 1, "rpm_trend": 0, "current_a": 1, "temperature_c": 25, "load_pct": 50})
        return v


class PLCConfigIn(BaseModel):
    manufacturer: str
    model: str
    protocol: str
    connection: str
    host: str | None = None
    port: int | None = Field(None, ge=1, le=65535)
    unit_id: int = Field(1, ge=0, le=247)
    timeout_s: float = Field(2, ge=0.1, le=30)
    poll_interval_s: float = Field(1, ge=0.2, le=60)


class PLCMappingIn(BaseModel):
    mapping: dict


class DecideIn(BaseModel):
    sensor_event_id: int | None = None
    phase: Literal["steady", "high_load", "startup", "shutdown"] | None = None
    fault: Literal["bearing", "imbalance", "looseness", "overheating"] | None = None


class SimStart(BaseModel):
    scenario: str | None = None
    fault: str | None = None
    interval_s: float | None = Field(None, ge=0.2, le=10)


class FeedbackSubmit(BaseModel):
    text: str = Field(..., min_length=3, max_length=2000)
    source_id: str = Field("operator_1", min_length=1, max_length=64)
    auto_process: bool = True


class FeedbackAnalyzeIn(BaseModel):
    feedback_id: int


class ClassPropose(BaseModel):
    name: str = Field(..., min_length=2, max_length=128)
    description: str = Field("", max_length=1000)
    parent_code: str | None = None
    proposer_id: str = "operator_1"


class ClassDecision(BaseModel):
    approver_id: str = Field(..., min_length=1)
    reason: str = Field("", max_length=500)


class ClassMerge(ClassDecision):
    into_id: int


class ValidationRunIn(BaseModel):
    feedback_id: int


class MemoryUpdateIn(BaseModel):
    condition: str
    observation: Literal["temporary_high_vibration", "sustained_high_vibration", "high_vibration_spikes", "elevated_temperature"]
    recommended_behavior: Literal["observe_before_fault_classification", "continue_monitoring", "flag_fault", "escalate_to_operator"]
    reason: str = Field("", max_length=500)
    source_id: str = "maintenance_engineer"
    class_code: str | None = None


class MemoryRollbackIn(BaseModel):
    version_id: int | None = None
    actor: str = "maintenance_engineer"
    reason: str = Field("manual rollback", max_length=500)


class EvalRunIn(BaseModel):
    name: str | None = Field(None, max_length=128)
    seed: int = Field(1234, ge=0, le=10_000_000)
    llm_mode: Literal["scripted", "live"] = "scripted"
