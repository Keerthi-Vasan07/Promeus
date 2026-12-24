"""Tamper-evident audit log (hash chain: entry_hash = sha256(prev_hash + canonical payload))."""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database.models import AuditLog, utcnow

GENESIS = "0" * 64


def _digest(prev: str, ts, actor, action, entity_type, entity_id, message, details, feedback_id=None) -> str:
    payload = json.dumps([ts.isoformat(), actor, action, entity_type, entity_id, message, details, feedback_id], sort_keys=True, default=str)
    return hashlib.sha256((prev + payload).encode()).hexdigest()


def audit(session: Session, actor: str, action: str, entity_type: str, entity_id, message: str = "", details: dict | None = None, feedback_id: int | None = None) -> AuditLog:
    prev = session.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).scalar_one_or_none()
    prev_hash = prev.entry_hash if prev else GENESIS
    ts = utcnow()
    eid = None if entity_id is None else str(entity_id)
    row = AuditLog(ts=ts, actor=actor, action=action, entity_type=entity_type, entity_id=eid, feedback_id=feedback_id, message=message,
                   details=details, prev_hash=prev_hash, entry_hash=_digest(prev_hash, ts, actor, action, entity_type, eid, message, details, feedback_id))
    session.add(row)
    session.flush()
    return row


def verify_chain(session: Session) -> dict:
    rows = session.execute(select(AuditLog).order_by(AuditLog.id)).scalars().all()
    prev = GENESIS
    for r in rows:
        expected = _digest(prev, r.ts, r.actor, r.action, r.entity_type, r.entity_id, r.message, r.details, r.feedback_id)
        if r.prev_hash != prev or r.entry_hash != expected:
            return {"ok": False, "entries": len(rows), "first_bad_id": r.id}
        prev = r.entry_hash
    return {"ok": True, "entries": len(rows), "first_bad_id": None}
