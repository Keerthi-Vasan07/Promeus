"""Adaptive memory: short-term, long-term, validated observations, semantic knowledge (classes), policies, feedback history."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend import constants as C
from backend.database.models import AgentMemory, FeedbackRecord, SemanticClass, to_dict, utcnow
from backend.knowledge.embeddings import EmbeddingBackend


class MemoryManager:
    def __init__(self, embedder: EmbeddingBackend):
        self.embedder = embedder
        self._qcache: dict[str, np.ndarray] = {}

    def _qvec(self, text: str) -> np.ndarray:
        if text not in self._qcache:
            if len(self._qcache) > 256:
                self._qcache.clear()
            self._qcache[text] = self.embedder.embed_one(text)
        return self._qcache[text]

    # ---- retrieval -------------------------------------------------------------------
    def retrieve(self, session: Session, condition: str | None, query: str, k: int = 4) -> list[dict]:
        rows = session.execute(select(AgentMemory).where(AgentMemory.memory_type == C.MEM_OBS, AgentMemory.status == C.MEM_ACTIVE)).scalars().all()
        if not rows:
            return []
        q = self._qvec(query)
        out = []
        for m in rows:
            sim = float(q @ np.asarray(m.embedding, dtype=np.float32)) if m.embedding and len(m.embedding) == len(q) else 0.0
            score = 0.6 * (1.0 if m.condition == condition else 0.0) + 0.4 * max(sim, 0.0)
            if score >= 0.3:
                out.append({"id": m.id, "condition": m.condition, "observation": m.observation, "behavior": m.behavior,
                            "content": m.content, "score": round(score, 3), "class_id": m.class_id})
        return sorted(out, key=lambda d: -d["score"])[:k]

    # ---- writes ----------------------------------------------------------------------------
    def add_validated_observation(self, session: Session, condition: str, observation: str, behavior: str, content: str, reason: str,
                                  class_id: int | None, feedback_id: int | None) -> AgentMemory:
        m = AgentMemory(memory_type=C.MEM_OBS, status=C.MEM_ACTIVE, condition=condition, observation=observation, behavior=behavior,
                        memory_key=C.memory_key(condition, observation, behavior), content=content, reason=reason, class_id=class_id,
                        feedback_id=feedback_id, embedding=[float(x) for x in self.embedder.embed_one(content)])
        session.add(m)
        session.flush()
        return m

    def record_short_term(self, session: Session, condition: str, content: str, ttl_minutes: int = 15, keep: int = 100) -> None:
        session.add(AgentMemory(memory_type=C.MEM_SHORT, status=C.MEM_ACTIVE, condition=condition, content=content,
                                expires_at=utcnow() + timedelta(minutes=ttl_minutes)))
        session.flush()
        ids = session.execute(select(AgentMemory.id).where(AgentMemory.memory_type == C.MEM_SHORT).order_by(AgentMemory.id.desc()).offset(keep)).scalars().all()
        if ids:
            session.execute(delete(AgentMemory).where(AgentMemory.id.in_(ids)))

    def consolidate(self, session: Session) -> dict:
        """Summarise short-term decisions into long-term memory entries (one per condition/action pair)."""
        rows = session.execute(select(AgentMemory).where(AgentMemory.memory_type == C.MEM_SHORT, AgentMemory.status == C.MEM_ACTIVE)).scalars().all()
        counts = Counter((r.condition, r.content.split("->")[-1].strip() if "->" in r.content else "n/a") for r in rows)
        created = 0
        for (cond, act), n in counts.items():
            if n < 3:
                continue
            session.add(AgentMemory(memory_type=C.MEM_LONG, status=C.MEM_ACTIVE, condition=cond, behavior=act,
                                    content=f"Consolidated: {n} recent decisions in {cond} resulted in '{act}'.", reason="short-term consolidation"))
            created += 1
        for r in rows:
            r.status = C.MEM_SUPERSEDED
        session.flush()
        return {"short_term_consolidated": len(rows), "long_term_created": created}

    # ---- contradiction / duplicates --------------------------------------------------------------
    def active_by_key(self, session: Session, key: str) -> AgentMemory | None:
        return session.execute(select(AgentMemory).where(AgentMemory.memory_key == key, AgentMemory.memory_type == C.MEM_OBS,
                                                          AgentMemory.status == C.MEM_ACTIVE)).scalars().first()

    def contradictions(self, session: Session, condition: str, observation: str, behavior: str) -> list[AgentMemory]:
        fam = C.OBS_FAMILY.get(observation)
        new_suppress = behavior in C.SUPPRESS_BEHAVIORS
        out = []
        for m in session.execute(select(AgentMemory).where(AgentMemory.memory_type == C.MEM_OBS, AgentMemory.status == C.MEM_ACTIVE,
                                                           AgentMemory.condition == condition)).scalars():
            if C.OBS_FAMILY.get(m.observation) == fam and (m.behavior in C.SUPPRESS_BEHAVIORS) != new_suppress:
                out.append(m)
        return out

    # ---- views -----------------------------------------------------------------------------------
    def snapshot(self, session: Session, limit: int = 60) -> dict:
        def rows(mt, status=None, lim=limit):
            q = select(AgentMemory).where(AgentMemory.memory_type == mt)
            if status:
                q = q.where(AgentMemory.status == status)
            return [to_dict(r) for r in session.execute(q.order_by(AgentMemory.id.desc()).limit(lim)).scalars()]
        classes = session.execute(select(SemanticClass).where(SemanticClass.status == C.CLASS_ACTIVE).order_by(SemanticClass.id)).scalars().all()
        fb = session.execute(select(FeedbackRecord).order_by(FeedbackRecord.id.desc()).limit(25)).scalars().all()
        return {
            "short_term": rows(C.MEM_SHORT, C.MEM_ACTIVE, 30), "long_term": rows(C.MEM_LONG),
            "validated_observations": rows(C.MEM_OBS),
            "semantic_knowledge": [{k: v for k, v in to_dict(c).items() if k in ("id", "code", "name", "description", "status", "version", "parent_id")} for c in classes],
            "feedback_history": [{"id": f.id, "text": f.text, "status": f.status, "source_id": f.source_id, "submitted_at": f.submitted_at.isoformat() + "Z"} for f in fb],
            "counts": {"validated_active": session.execute(select(func.count()).select_from(AgentMemory).where(AgentMemory.memory_type == C.MEM_OBS, AgentMemory.status == C.MEM_ACTIVE)).scalar(),
                       "validated_total": session.execute(select(func.count()).select_from(AgentMemory).where(AgentMemory.memory_type == C.MEM_OBS)).scalar()},
        }
