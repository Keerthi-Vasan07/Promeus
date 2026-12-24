"""Semantic class management: matching, proposals, duplicate detection, hierarchy, merge, versioned history."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend import constants as C
from backend.database.models import (AgentMemory, ClassHistory, ClassProposal, ClassRelationship, FeedbackRecord,
                                     SemanticClass, to_dict, utcnow)
from backend.feedback.schemas import LLMFeedbackAnalysis
from backend.knowledge.embeddings import EmbeddingBackend
from backend.knowledge.vector_index import VectorIndex

LIVE = (C.CLASS_ACTIVE, C.CLASS_PENDING)


@dataclass
class ClassMatch:
    matched_class_id: int | None = None
    matched_code: str | None = None
    score: float | None = None
    proposal_needed: bool = False
    proposed_name: str | None = None
    proposed_description: str | None = None
    parent_class_id: int | None = None
    duplicate_of_id: int | None = None
    duplicate_score: float | None = None
    similar: list = field(default_factory=list)
    llm_match_verified: bool | None = None
    note: str = ""


class ClassManager:
    def __init__(self, embedder: EmbeddingBackend, match_threshold: float | None = None, duplicate_threshold: float | None = None):
        self.embedder = embedder
        self.match_thr = match_threshold if match_threshold is not None else embedder.default_match_threshold
        self.dup_thr = duplicate_threshold if duplicate_threshold is not None else embedder.default_duplicate_threshold

    # ---- helpers -------------------------------------------------------------
    @staticmethod
    def text_of(name: str, description: str) -> str:
        return f"{name}. {description}".strip()

    def _vec(self, cls: SemanticClass) -> np.ndarray:
        if not cls.embedding or len(cls.embedding) != self.embedder.dim:
            cls.embedding = [float(x) for x in self.embedder.embed_one(self.text_of(cls.name, cls.description))]
        return np.asarray(cls.embedding, dtype=np.float32)

    def next_code(self, session: Session) -> str:
        codes = session.execute(select(SemanticClass.code)).scalars().all()
        nums = [int(c[1:]) for c in codes if c[1:].isdigit()]
        return f"F{(max(nums) if nums else 0) + 1:03d}"

    def get(self, session: Session, class_id: int) -> SemanticClass | None:
        return session.get(SemanticClass, class_id)

    def by_code(self, session: Session, code: str | None) -> SemanticClass | None:
        if not code:
            return None
        return session.execute(select(SemanticClass).where(SemanticClass.code == code.strip().upper())).scalar_one_or_none()

    def live_classes(self, session: Session) -> list[SemanticClass]:
        return list(session.execute(select(SemanticClass).where(SemanticClass.status.in_(LIVE)).order_by(SemanticClass.id)).scalars())

    def for_prompt(self, session: Session) -> list[dict]:
        return [{"code": c.code, "name": c.name, "description": c.description} for c in self.live_classes(session)]

    def _index(self, session: Session) -> VectorIndex:
        cls = self.live_classes(session)
        if not cls:
            return VectorIndex([], np.zeros((0, self.embedder.dim)))
        return VectorIndex([c.id for c in cls], np.stack([self._vec(c) for c in cls]))

    def _history(self, session: Session, cls: SemanticClass, event: str, actor: str, reason: str) -> None:
        session.add(ClassHistory(class_id=cls.id, version=cls.version, event=event, actor=actor, reason=reason,
                                 snapshot=to_dict(cls)))

    def relate(self, session: Session, a: int, b: int, rel: str, score: float | None = None) -> None:
        exists = session.execute(select(ClassRelationship).where(ClassRelationship.from_class_id == a, ClassRelationship.to_class_id == b,
                                                                  ClassRelationship.relation_type == rel)).scalar_one_or_none()
        if not exists and a != b:
            session.add(ClassRelationship(from_class_id=a, to_class_id=b, relation_type=rel, score=score))

    # ---- creation -------------------------------------------------------------
    def create_class(self, session: Session, name: str, description: str, status: str = C.CLASS_PENDING, parent_id: int | None = None,
                     origin: str = "seed", feedback_id: int | None = None, actor: str = "system", reason: str = "", code: str | None = None) -> SemanticClass:
        cls = SemanticClass(code=code or self.next_code(session), name=name.strip(), description=description.strip(), status=status,
                            parent_id=parent_id, origin=origin, source_feedback_id=feedback_id)
        self._vec(cls)
        session.add(cls)
        session.flush()
        if parent_id:
            self.relate(session, parent_id, cls.id, "parent_of")
        self._history(session, cls, "created" if status == C.CLASS_ACTIVE else "proposed", actor, reason or f"origin={origin}")
        return cls

    # ---- matching ----------------------------------------------------------------
    def match(self, session: Session, a: LLMFeedbackAnalysis) -> ClassMatch:
        idx = self._index(session)
        by_id = {c.id: c for c in self.live_classes(session)}
        m = ClassMatch()
        parent = self.by_code(session, a.parent_class_code)
        m.parent_class_id = parent.id if parent and parent.status in LIVE else None
        proposes = a.proposes_new_class and a.new_class_name.strip()
        if proposes:
            q = self.embedder.embed_one(self.text_of(a.new_class_name, a.new_class_description))
            hits = idx.search(q, 4)
            m.similar = [{"class_id": i, "code": by_id[i].code, "name": by_id[i].name, "score": round(s, 3)} for i, s in hits if i in by_id]
            if hits and hits[0][1] >= self.dup_thr:
                bid, bs = hits[0]
                m.matched_class_id, m.matched_code, m.score = bid, by_id[bid].code, bs
                m.duplicate_of_id, m.duplicate_score = bid, bs
                m.note = f"Proposed class '{a.new_class_name}' is a semantic duplicate of {by_id[bid].code} '{by_id[bid].name}' (similarity {bs:.2f} >= {self.dup_thr:.2f}); reusing it."
            else:
                m.proposal_needed, m.proposed_name, m.proposed_description = True, a.new_class_name.strip(), a.new_class_description.strip()
                if hits:
                    m.score = hits[0][1]
                m.note = "No sufficiently similar class exists; new class proposed (pending validation)."
            return m
        q = self.embedder.embed_one(f"{a.summary}. {a.condition} {a.observation}".strip())
        hits = idx.search(q, 4)
        m.similar = [{"class_id": i, "code": by_id[i].code, "name": by_id[i].name, "score": round(s, 3)} for i, s in hits if i in by_id]
        llm_cls = self.by_code(session, a.matched_class_code)
        if llm_cls and llm_cls.id in by_id:
            s_llm = float(q @ self._vec(llm_cls))
            top_id = hits[0][0] if hits else None
            if top_id == llm_cls.id or s_llm >= self.match_thr * 0.7:
                m.matched_class_id, m.matched_code, m.score, m.llm_match_verified = llm_cls.id, llm_cls.code, s_llm, True
                m.note = f"LLM-suggested class {llm_cls.code} verified by embedding similarity {s_llm:.2f}."
            else:
                m.llm_match_verified = False
                m.note = f"LLM suggested {llm_cls.code} but embedding similarity is only {s_llm:.2f}; suggestion not trusted."
        if m.matched_class_id is None and hits and hits[0][1] >= self.match_thr:
            bid, bs = hits[0]
            m.matched_class_id, m.matched_code, m.score = bid, by_id[bid].code, bs
            m.note = (m.note + " " if m.note else "") + f"Best embedding match {by_id[bid].code} ({bs:.2f})."
        if m.matched_class_id is None and not m.note:
            m.note = "No existing class matched and the LLM did not propose a new one."
        return m

    # ---- proposals / lifecycle ---------------------------------------------------------
    def create_proposal(self, session: Session, feedback_id: int | None, m: ClassMatch, actor: str = "system") -> tuple[SemanticClass, ClassProposal]:
        cls = self.create_class(session, m.proposed_name, m.proposed_description or "", C.CLASS_PENDING, m.parent_class_id,
                                origin="feedback" if feedback_id else "manual", feedback_id=feedback_id, actor=actor,
                                reason="proposed from feedback" if feedback_id else "manual proposal")
        nearest = m.similar[0] if m.similar else None
        prop = ClassProposal(feedback_id=feedback_id, class_id=cls.id, name=cls.name, description=cls.description,
                             parent_class_id=m.parent_class_id, nearest_class_id=nearest["class_id"] if nearest else None,
                             nearest_score=nearest["score"] if nearest else None, status="pending")
        session.add(prop)
        for s in m.similar:
            if s["score"] >= self.match_thr:
                self.relate(session, cls.id, s["class_id"], "similar_to", s["score"])
        session.flush()
        return cls, prop

    def _decide_proposals(self, session: Session, class_id: int, status: str, actor: str, reason: str) -> None:
        for p in session.execute(select(ClassProposal).where(ClassProposal.class_id == class_id, ClassProposal.status == "pending")).scalars():
            p.status, p.decided_by, p.decided_at, p.reason = status, actor, utcnow(), reason

    def activate(self, session: Session, cls: SemanticClass, actor: str, reason: str) -> SemanticClass:
        if cls.status == C.CLASS_ACTIVE:
            return cls
        cls.status, cls.version = C.CLASS_ACTIVE, cls.version + 1
        self._decide_proposals(session, cls.id, "approved", actor, reason)
        self._history(session, cls, "approved", actor, reason)
        return cls

    def reject(self, session: Session, cls: SemanticClass, actor: str, reason: str) -> SemanticClass:
        cls.status, cls.version = C.CLASS_REJECTED, cls.version + 1
        self._decide_proposals(session, cls.id, "rejected", actor, reason)
        self._history(session, cls, "rejected", actor, reason)
        return cls

    def deprecate(self, session: Session, cls: SemanticClass, actor: str, reason: str) -> SemanticClass:
        cls.status, cls.version = C.CLASS_DEPRECATED, cls.version + 1
        self._history(session, cls, "deprecated", actor, reason)
        return cls

    def merge(self, session: Session, source: SemanticClass, target: SemanticClass, actor: str, reason: str) -> SemanticClass:
        if source.id == target.id:
            raise ValueError("cannot merge a class into itself")
        if target.status != C.CLASS_ACTIVE:
            raise ValueError("merge target must be an active class")
        source.status, source.merged_into_id, source.version = C.CLASS_MERGED, target.id, source.version + 1
        self.relate(session, source.id, target.id, "merged_into", 1.0)
        session.execute(update(AgentMemory).where(AgentMemory.class_id == source.id).values(class_id=target.id))
        session.execute(update(FeedbackRecord).where(FeedbackRecord.class_id == source.id).values(class_id=target.id))
        self._decide_proposals(session, source.id, "rejected", actor, f"merged into {target.code}")
        target.version += 1
        self._history(session, source, "merged", actor, f"merged into {target.code}: {reason}")
        self._history(session, target, "absorbed", actor, f"absorbed {source.code}: {reason}")
        return target

    # ---- views ----------------------------------------------------------------------
    def duplicate_pairs(self, session: Session) -> list[dict]:
        cls = self.live_classes(session)
        out = []
        for i, a in enumerate(cls):
            for b in cls[i + 1:]:
                s = float(self._vec(a) @ self._vec(b))
                if s >= self.dup_thr:
                    out.append({"a": {"id": a.id, "code": a.code, "name": a.name}, "b": {"id": b.id, "code": b.code, "name": b.name}, "score": round(s, 3)})
        return sorted(out, key=lambda d: -d["score"])

    def similar_to(self, session: Session, cls: SemanticClass, k: int = 4) -> list[dict]:
        idx = self._index(session)
        by_id = {c.id: c for c in self.live_classes(session)}
        return [{"class_id": i, "code": by_id[i].code, "name": by_id[i].name, "score": round(s, 3)}
                for i, s in idx.search(self._vec(cls), k + 1) if i != cls.id and i in by_id][:k]

    def history(self, session: Session, class_id: int) -> list[dict]:
        rows = session.execute(select(ClassHistory).where(ClassHistory.class_id == class_id).order_by(ClassHistory.id)).scalars()
        return [{**to_dict(r), "snapshot": {k: v for k, v in (r.snapshot or {}).items() if k not in ("embedding",)}} for r in rows]

    def relationships(self, session: Session) -> list[dict]:
        return [to_dict(r) for r in session.execute(select(ClassRelationship).order_by(ClassRelationship.id)).scalars()]
