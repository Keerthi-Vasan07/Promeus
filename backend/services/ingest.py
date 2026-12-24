"""Sensor-window ingestion: edge pipeline -> persisted SensorEvent (shared by simulator, seeding and the telemetry API)."""
from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.database.models import SensorEvent
from backend.edge.simulator import TelemetryWindow
from backend.services.context import AppContext


def _event_from_result(r, samples, rpm, rpm_trend, current_a, temperature_c, load_pct, source, scenario, phase, fault, simulated, source_metadata=None) -> SensorEvent:
    return SensorEvent(source=source, source_metadata=source_metadata, is_simulated=simulated, scenario=scenario, sim_phase=phase, sim_fault=fault,
                       operating_condition=r.operating_condition, rpm=float(rpm), rpm_trend=float(rpm_trend), current_a=float(current_a),
                       temperature_c=float(temperature_c), load_pct=float(load_pct), samples=[round(float(v), 5) for v in samples],
                       features={k: round(float(v), 5) for k, v in r.features.items()}, edge_label=r.prediction.label,
                       anomaly_prob=float(r.prediction.anomaly_prob), edge_confidence=float(r.prediction.confidence),
                       edge_latency_ms=float(r.latency_ms), inference_source=r.inference_source)


def ingest_window(ctx: AppContext, session: Session, w: TelemetryWindow, scenario: str, source: str = "simulation") -> SensorEvent:
    r = ctx.edge.process(w.samples, w.rpm, w.rpm_trend, w.current_a, w.temperature_c, w.load_pct)
    ev = _event_from_result(r, w.samples, w.rpm, w.rpm_trend, w.current_a, w.temperature_c, w.load_pct, source, scenario, w.phase, w.fault, True)
    session.add(ev)
    session.flush()
    return ev


def ingest_external(ctx: AppContext, session: Session, p: dict) -> SensorEvent:
    r = ctx.edge.process(p["samples"], p["rpm"], p.get("rpm_trend", 0.0), p["current_a"], p["temperature_c"], p["load_pct"],
                         p.get("device_label"), p.get("device_score"))
    ev = _event_from_result(r, p["samples"], p["rpm"], p.get("rpm_trend", 0.0), p["current_a"], p["temperature_c"], p["load_pct"],
                            p.get("source", "external"), p.get("scenario", "external"), None, None, bool(p.get("is_simulated", False)), p.get("source_metadata"))
    session.add(ev)
    session.flush()
    return ev


def prune(ctx: AppContext, session: Session) -> None:
    keep = ctx.settings.sensor_retention
    cutoff = session.execute(select(SensorEvent.id).order_by(SensorEvent.id.desc()).offset(keep).limit(1)).scalar()
    if cutoff:
        from backend.database.models import AgentDecision
        session.execute(delete(AgentDecision).where(AgentDecision.sensor_event_id <= cutoff))
        session.execute(delete(SensorEvent).where(SensorEvent.id <= cutoff))


def event_dict(ev: SensorEvent, include_samples: bool = False) -> dict:
    from backend.database.models import to_dict
    return to_dict(ev, include_heavy=include_samples)
