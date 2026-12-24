"""Relational schema for PROMEUS (SQLAlchemy 2.0 declarative).

JSON columns are used only where the payload is genuinely document-shaped
(raw sample windows, embeddings, raw LLM output, policy snapshots, tool outputs).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


HEAVY_COLUMNS = {"embedding", "samples"}


def to_dict(obj, include_heavy: bool = False) -> dict:
    out = {}
    for col in obj.__table__.columns:
        if not include_heavy and col.name in HEAVY_COLUMNS:
            continue
        value = getattr(obj, col.name)
        if isinstance(value, datetime):
            value = value.isoformat() + "Z"
        out[col.name] = value
    return out


class SensorEvent(Base):
    __tablename__ = "sensor_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    source: Mapped[str] = mapped_column(String(32), default="simulation")        # simulation | manual | plc | external
    source_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)    # non-secret PLC config/mapping snapshot
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    scenario: Mapped[str | None] = mapped_column(String(48))
    sim_phase: Mapped[str | None] = mapped_column(String(24))                    # simulator ground truth (never used by the agent)
    sim_fault: Mapped[str | None] = mapped_column(String(24))
    operating_condition: Mapped[str] = mapped_column(String(32), index=True)     # inferred from telemetry
    rpm: Mapped[float] = mapped_column(Float)
    rpm_trend: Mapped[float] = mapped_column(Float, default=0.0)
    current_a: Mapped[float] = mapped_column(Float)
    temperature_c: Mapped[float] = mapped_column(Float)
    load_pct: Mapped[float] = mapped_column(Float)
    samples: Mapped[list] = mapped_column(JSON)                                  # 128-sample window
    features: Mapped[dict] = mapped_column(JSON)
    edge_label: Mapped[str] = mapped_column(String(16), index=True)
    anomaly_prob: Mapped[float] = mapped_column(Float)
    edge_confidence: Mapped[float] = mapped_column(Float)
    edge_latency_ms: Mapped[float] = mapped_column(Float)
    inference_source: Mapped[str] = mapped_column(String(24), default="host_int8_sim")


class AcquisitionProfile(Base):
    __tablename__ = "acquisition_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, default="default")
    config: Mapped[dict] = mapped_column(JSON, default=dict)  # excludes credentials
    mapping: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class PolicyVersion(Base):
    __tablename__ = "policy_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, unique=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("policy_versions.id"))
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)   # active | superseded | rolled_back
    policy: Mapped[dict] = mapped_column(JSON)                                       # full snapshot (versioned)
    reason: Mapped[str] = mapped_column(Text, default="")
    change_summary: Mapped[str] = mapped_column(Text, default="")
    feedback_id: Mapped[int | None] = mapped_column(Integer, index=True)       # soft reference (breaks FK cycle)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime)
    rollback_reason: Mapped[str | None] = mapped_column(Text)


class FeedbackSource(Base):
    __tablename__ = "feedback_sources"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(24))          # human | authorized_expert | anonymous | llm | system
    base_trust: Mapped[float] = mapped_column(Float, default=0.5)
    can_approve: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_count: Mapped[int] = mapped_column(Integer, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SemanticClass(Base):
    __tablename__ = "semantic_classes"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("semantic_classes.id"))
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("semantic_classes.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    origin: Mapped[str] = mapped_column(String(16), default="seed")                  # seed | feedback | manual
    source_feedback_id: Mapped[int | None] = mapped_column(Integer)                  # soft reference (breaks FK cycle)
    embedding: Mapped[list | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class ClassHistory(Base):
    __tablename__ = "class_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("semantic_classes.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    event: Mapped[str] = mapped_column(String(32))
    actor: Mapped[str] = mapped_column(String(64), default="system")
    reason: Mapped[str] = mapped_column(Text, default="")
    snapshot: Mapped[dict] = mapped_column(JSON)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClassRelationship(Base):
    __tablename__ = "class_relationships"
    __table_args__ = (UniqueConstraint("from_class_id", "to_class_id", "relation_type", name="uq_class_rel"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    from_class_id: Mapped[int] = mapped_column(ForeignKey("semantic_classes.id"), index=True)
    to_class_id: Mapped[int] = mapped_column(ForeignKey("semantic_classes.id"), index=True)
    relation_type: Mapped[str] = mapped_column(String(24))       # parent_of | similar_to | duplicate_of | conflicts_with | merged_into
    score: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class FeedbackRecord(Base):
    __tablename__ = "feedback_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    source_id: Mapped[str] = mapped_column(ForeignKey("feedback_sources.id"), index=True)
    status: Mapped[str] = mapped_column(String(24), default="SUBMITTED", index=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("semantic_classes.id"))
    trust_score: Mapped[float | None] = mapped_column(Float)
    decision: Mapped[str | None] = mapped_column(String(12))          # approve | reject | defer
    decision_code: Mapped[str | None] = mapped_column(String(40))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    memory_id: Mapped[int | None] = mapped_column(Integer)                         # soft reference to agent_memories.id
    policy_version_id: Mapped[int | None] = mapped_column(Integer)                  # soft reference to policy_versions.id
    rolled_back: Mapped[bool] = mapped_column(Boolean, default=False)
    origin: Mapped[str] = mapped_column(String(16), default="user")   # user | manual_structured | experiment


class FeedbackAnalysis(Base):
    __tablename__ = "feedback_analysis"
    id: Mapped[int] = mapped_column(primary_key=True)
    feedback_id: Mapped[int] = mapped_column(ForeignKey("feedback_records.id"), index=True)
    backend: Mapped[str] = mapped_column(String(24))
    model_name: Mapped[str] = mapped_column(String(96))
    status: Mapped[str] = mapped_column(String(12))                   # ok | pending
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    raw_response: Mapped[str | None] = mapped_column(Text)
    parsed: Mapped[dict | None] = mapped_column(JSON)
    intent: Mapped[str | None] = mapped_column(String(24))
    condition: Mapped[str | None] = mapped_column(String(48))
    observation: Mapped[str | None] = mapped_column(String(48))
    behavior: Mapped[str | None] = mapped_column(String(48))
    memory_key: Mapped[str | None] = mapped_column(String(160), index=True)
    llm_confidence: Mapped[float | None] = mapped_column(Float)       # recorded, never used as evidence
    matched_class_id: Mapped[int | None] = mapped_column(ForeignKey("semantic_classes.id"))
    match_score: Mapped[float | None] = mapped_column(Float)
    match_note: Mapped[str | None] = mapped_column(Text)
    proposed_class_name: Mapped[str | None] = mapped_column(String(128))
    proposed_class_description: Mapped[str | None] = mapped_column(Text)
    duplicate_class_id: Mapped[int | None] = mapped_column(ForeignKey("semantic_classes.id"))
    duplicate_score: Mapped[float | None] = mapped_column(Float)
    conflict_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    conflict_detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClassProposal(Base):
    __tablename__ = "class_proposals"
    id: Mapped[int] = mapped_column(primary_key=True)
    feedback_id: Mapped[int | None] = mapped_column(ForeignKey("feedback_records.id"), index=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("semantic_classes.id"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text, default="")
    parent_class_id: Mapped[int | None] = mapped_column(ForeignKey("semantic_classes.id"))
    nearest_class_id: Mapped[int | None] = mapped_column(ForeignKey("semantic_classes.id"))
    nearest_score: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[str | None] = mapped_column(String(64))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TrustScore(Base):
    __tablename__ = "trust_scores"
    id: Mapped[int] = mapped_column(primary_key=True)
    feedback_id: Mapped[int] = mapped_column(ForeignKey("feedback_records.id"), index=True)
    source_id: Mapped[str] = mapped_column(String(64))
    score: Mapped[float] = mapped_column(Float)
    threshold: Mapped[float] = mapped_column(Float)
    reliability: Mapped[float] = mapped_column(Float)
    context: Mapped[float] = mapped_column(Float)
    consistency: Mapped[float] = mapped_column(Float)
    quality: Mapped[float] = mapped_column(Float)
    corroboration: Mapped[float] = mapped_column(Float)
    independent_sources: Mapped[int] = mapped_column(Integer)
    required_sources: Mapped[int] = mapped_column(Integer)
    authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ValidationResult(Base):
    __tablename__ = "validation_results"
    __table_args__ = (Index("ix_validation_feedback_run", "feedback_id", "run_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    feedback_id: Mapped[int] = mapped_column(ForeignKey("feedback_records.id"), index=True)
    run_id: Mapped[str] = mapped_column(String(36))
    stage: Mapped[str] = mapped_column(String(32))
    stage_order: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12))        # passed | failed | warning | skipped
    score: Mapped[float | None] = mapped_column(Float)
    message: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RegressionRun(Base):
    __tablename__ = "regression_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    feedback_id: Mapped[int | None] = mapped_column(ForeignKey("feedback_records.id"), index=True)
    policy_version_id: Mapped[int | None] = mapped_column(ForeignKey("policy_versions.id"))
    baseline_policy_version_id: Mapped[int | None] = mapped_column(ForeignKey("policy_versions.id"))
    tasks_total: Mapped[int] = mapped_column(Integer)
    success_before: Mapped[float] = mapped_column(Float)
    success_after: Mapped[float] = mapped_column(Float)
    drop: Mapped[float] = mapped_column(Float)
    max_drop: Mapped[float] = mapped_column(Float)
    regressed_tasks: Mapped[list] = mapped_column(JSON)
    fixed_tasks: Mapped[list] = mapped_column(JSON)
    safety_regressions: Mapped[int] = mapped_column(Integer, default=0)
    regression_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    rolled_back: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AgentMemory(Base):
    __tablename__ = "agent_memories"
    id: Mapped[int] = mapped_column(primary_key=True)
    memory_type: Mapped[str] = mapped_column(String(24), index=True)
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    condition: Mapped[str | None] = mapped_column(String(48), index=True)
    observation: Mapped[str | None] = mapped_column(String(48))
    behavior: Mapped[str | None] = mapped_column(String(48))
    memory_key: Mapped[str | None] = mapped_column(String(160), index=True)
    content: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("semantic_classes.id"))
    feedback_id: Mapped[int | None] = mapped_column(ForeignKey("feedback_records.id"))
    policy_version_id: Mapped[int | None] = mapped_column(ForeignKey("policy_versions.id"))
    superseded_by_id: Mapped[int | None] = mapped_column(ForeignKey("agent_memories.id"))
    support_count: Mapped[int] = mapped_column(Integer, default=0)
    embedding: Mapped[list | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)


class AgentDecision(Base):
    __tablename__ = "agent_decisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    sensor_event_id: Mapped[int | None] = mapped_column(ForeignKey("sensor_events.id"), index=True)
    policy_version_id: Mapped[int | None] = mapped_column(ForeignKey("policy_versions.id"))
    operating_condition: Mapped[str] = mapped_column(String(32))
    edge_label: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(48), index=True)
    severity: Mapped[str] = mapped_column(String(12))
    explanation: Mapped[str] = mapped_column(Text)
    llm_explanation: Mapped[str | None] = mapped_column(Text)
    tools: Mapped[list] = mapped_column(JSON)
    tool_results: Mapped[dict] = mapped_column(JSON)
    retrieved_memory_ids: Mapped[list] = mapped_column(JSON)
    applied_rule_ids: Mapped[list] = mapped_column(JSON)
    foundation_backend: Mapped[str] = mapped_column(String(24), default="rules")
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(64), default="system")
    action: Mapped[str] = mapped_column(String(48), index=True)
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str | None] = mapped_column(String(48))
    feedback_id: Mapped[int | None] = mapped_column(Integer, index=True)       # links every related event to its feedback workflow
    message: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[dict | None] = mapped_column(JSON)
    prev_hash: Mapped[str | None] = mapped_column(String(64))
    entry_hash: Mapped[str] = mapped_column(String(64))


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(12), default="running")
    dataset_label: Mapped[str] = mapped_column(String(64), default="synthetic_scripted_v1")
    llm_mode: Mapped[str] = mapped_column(String(12), default="scripted")   # scripted | live
    seed: Mapped[int] = mapped_column(Integer, default=1234)
    config: Mapped[dict | None] = mapped_column(JSON)
    summary: Mapped[dict | None] = mapped_column(JSON)
    notes: Mapped[str | None] = mapped_column(Text)
    integrity_before: Mapped[str | None] = mapped_column(String(64))
    integrity_after: Mapped[str | None] = mapped_column(String(64))
    integrity_ok: Mapped[bool | None] = mapped_column(Boolean)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class ExperimentMetric(Base):
    __tablename__ = "experiment_metrics"
    __table_args__ = (Index("ix_metric_exp_cfg", "experiment_id", "configuration"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    experiment_id: Mapped[int] = mapped_column(ForeignKey("experiments.id"))
    configuration: Mapped[str] = mapped_column(String(32))     # A_baseline | B_unrestricted | C_validated | D_validated_rollback
    metric: Mapped[str] = mapped_column(String(64))
    value: Mapped[float | None] = mapped_column(Float)          # NULL = not measured in this run
    unit: Mapped[str] = mapped_column(String(16), default="")
    measured: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str | None] = mapped_column(Text)


class ModelRegistry(Base):
    __tablename__ = "model_registry"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    role: Mapped[str] = mapped_column(String(24))            # edge_model | foundation_model
    version: Mapped[str] = mapped_column(String(24), default="1")
    artifact_path: Mapped[str] = mapped_column(String(512))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    frozen: Mapped[bool] = mapped_column(Boolean, default=True)
    registered_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_verified_ok: Mapped[bool | None] = mapped_column(Boolean)
