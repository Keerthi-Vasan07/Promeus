"""Initial demo data. Telemetry seeded here is SIMULATED (scenario='seed_demo')."""
from __future__ import annotations

import numpy as np
from sqlalchemy import func, select

from backend import constants as C
from backend.database.models import FeedbackSource, SensorEvent
from backend.edge.simulator import MotorSimulator
from backend.evaluation.integrity import register_models
from backend.services.audit import audit
from backend.services.context import AppContext
from backend.services.ingest import ingest_window

SOURCES = [
    ("maintenance_engineer", "Maintenance Engineer (authorised)", "authorized_expert", 0.90, True),
    ("operator_1", "Operator 1", "human", 0.55, False),
    ("operator_2", "Operator 2", "human", 0.55, False),
    ("operator_3", "Operator 3", "human", 0.55, False),
    ("anonymous_api", "Anonymous API client", "anonymous", 0.30, False),
    ("llm_agent", "LLM agent output (never independent)", "llm", 0.0, False),
]

CLASSES = [
    ("F001", "Mechanical Fault", "Parent concept for mechanical degradation of rotating machinery.", None),
    ("F002", "Bearing Wear", "Impulsive vibration from degraded rolling-element bearings.", "F001"),
    ("F003", "Rotor Imbalance", "Uneven mass distribution producing strong 1x vibration at running speed.", "F001"),
    ("F004", "Mechanical Looseness", "Loose mounting or components producing harmonics of running speed.", "F001"),
    ("F005", "Thermal Overload", "Winding or bearing temperature above the safe operating range.", None),
]


def seed_database(ctx: AppContext, with_telemetry: bool = True) -> dict:
    out = {"sources": 0, "classes": 0, "events": 0}
    with ctx.db.session() as s:
        ctx.policies.ensure_baseline(s)
        register_models(s, ctx.settings)
        for sid, name, kind, trust, can in SOURCES:
            if s.get(FeedbackSource, sid) is None:
                s.add(FeedbackSource(id=sid, display_name=name, kind=kind, base_trust=trust, can_approve=can))
                out["sources"] += 1
        s.flush()
        for code, name, desc, parent in CLASSES:
            if ctx.classes.by_code(s, code) is None:
                p = ctx.classes.by_code(s, parent) if parent else None
                ctx.classes.create_class(s, name, desc, C.CLASS_ACTIVE, p.id if p else None, origin="seed", code=code, reason="seed data")
                out["classes"] += 1
        if with_telemetry and (s.execute(select(func.count()).select_from(SensorEvent)).scalar() or 0) == 0:
            sim = MotorSimulator(42)
            plan = ([("startup", None, np.linspace(0.05, 0.95, 10))] + [("steady", None, [None] * 20)] + [("high_load", None, [None] * 10)]
                    + [("shutdown", None, np.linspace(0.05, 0.95, 8))] + [("steady", "bearing", [None] * 6)] + [("high_load", "imbalance", [None] * 4)])
            for phase, fault, progs in plan:
                for p in progs:
                    ev = ingest_window(ctx, s, sim.window(phase, fault, None if p is None else float(p)), "seed_demo")
                    ctx.agent.decide(s, ev)
                    out["events"] += 1
        if out["sources"] or out["classes"] or out["events"]:
            audit(s, "system", "seed", "database", None, f"Seeded demo data: {out}", out)
    return out
