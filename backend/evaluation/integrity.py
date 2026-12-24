"""SHA-256 integrity verification of frozen model artifacts."""
from __future__ import annotations

import hashlib
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.database.models import ModelRegistry, utcnow


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _artifacts(settings: Settings):
    return [("edge_model_int8", "edge_model", "1.0", Path(settings.edge_model_path)),
            ("foundation_reasoner", "foundation_model", "1.0", Path(settings.foundation_artifact_path))]


def register_models(session: Session, settings: Settings) -> None:
    for name, role, ver, path in _artifacts(settings):
        if session.execute(select(ModelRegistry).where(ModelRegistry.name == name)).scalar_one_or_none() is None and path.exists():
            session.add(ModelRegistry(name=name, role=role, version=ver, artifact_path=str(path), sha256=sha256_file(path),
                                      size_bytes=path.stat().st_size, frozen=True))
    session.flush()


def verify_models(session: Session, settings: Settings) -> dict:
    out, ok_all = [], True
    for row in session.execute(select(ModelRegistry)).scalars():
        p = Path(row.artifact_path)
        actual = sha256_file(p) if p.exists() else None
        ok = actual == row.sha256
        row.last_verified_at, row.last_verified_ok = utcnow(), ok
        ok_all &= ok
        out.append({"name": row.name, "role": row.role, "version": row.version, "path": row.artifact_path, "expected_sha256": row.sha256,
                    "actual_sha256": actual, "ok": ok, "size_bytes": row.size_bytes, "frozen": row.frozen})
    return {"ok": ok_all and bool(out), "models": out, "checked_at": utcnow().isoformat() + "Z"}


def hash_artifacts(settings: Settings) -> dict:
    return {name: sha256_file(p) for name, _r, _v, p in _artifacts(settings) if p.exists()}
