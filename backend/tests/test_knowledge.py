import numpy as np
import pytest

from backend.feedback.schemas import LLMFeedbackAnalysis
from backend.knowledge.embeddings import HashingBackend
from backend.knowledge.vector_index import HAVE_FAISS, VectorIndex
from backend.evaluation.scenarios import A

E = HashingBackend()
STARTUP = "Startup Transient Vibration. Temporary vibration observed during motor startup."


def sim(a, b):
    return float(E.embed_one(a) @ E.embed_one(b))


def test_paraphrases_are_above_duplicate_threshold_and_distinct_concepts_below():
    assert sim(STARTUP, "Motor Start-up Transient. Brief vibration transient while the motor spins up.") >= E.default_duplicate_threshold
    assert sim("Shutdown Transient Vibration. Temporary vibration while the motor spins down.", STARTUP) < E.default_duplicate_threshold   # startup != shutdown
    assert sim(STARTUP, "Rotor Imbalance. Uneven mass distribution producing strong 1x vibration.") < E.default_match_threshold


def test_embeddings_are_normalised_and_deterministic():
    v = E.embed(["a motor", "a motor"])
    assert np.allclose(np.linalg.norm(v, axis=1), 1.0) and np.allclose(v[0], v[1])


@pytest.mark.skipif(not HAVE_FAISS, reason="faiss not installed")
def test_faiss_and_numpy_backends_agree():
    texts = ["bearing wear", "rotor imbalance", "startup transient", "thermal overload"]
    m = E.embed(texts)
    q = E.embed_one("imbalance of the rotor")
    f, n = VectorIndex([1, 2, 3, 4], m, use_faiss=True), VectorIndex([1, 2, 3, 4], m, use_faiss=False)
    assert f.backend == "faiss" and n.backend == "numpy"
    fs, ns = dict(f.search(q, 4)), dict(n.search(q, 4))
    assert f.search(q, 1)[0][0] == n.search(q, 1)[0][0] == 2                 # same top hit (lower ranks may be tied near 0)
    assert all(abs(fs[i] - ns[i]) < 1e-5 for i in fs)                         # identical scores


def test_empty_index_returns_nothing():
    assert VectorIndex([], np.zeros((0, 8))).search(np.zeros(8), 3) == []


def parsed(**kw):
    return LLMFeedbackAnalysis.model_validate(A(**kw) if False else kw)


def test_new_class_is_proposed_pending_and_numbered(ctx):
    a = LLMFeedbackAnalysis.model_validate(A("motor_startup", "temporary_high_vibration", "observe_before_fault_classification", "s", new_name="Startup Transient Vibration", new_desc="Temporary vibration observed during motor startup."))
    with ctx.db.session() as s:
        m = ctx.classes.match(s, a)
        assert m.proposal_needed and m.matched_class_id is None
        cls, prop = ctx.classes.create_proposal(s, None, m)
        assert cls.code == "F006" and cls.status == "pending" and prop.status == "pending"


def test_semantic_duplicate_of_existing_class_is_detected_and_reused(ctx):
    a = LLMFeedbackAnalysis.model_validate(A("x", "temporary_high_vibration", "continue_monitoring", "s", new_name="Bearing Wear", new_desc="Impulsive vibration from worn rolling bearings."))
    with ctx.db.session() as s:
        m = ctx.classes.match(s, a)
        assert not m.proposal_needed and m.duplicate_of_id == m.matched_class_id and m.matched_code == "F002" and m.duplicate_score >= ctx.classes.dup_thr


def test_llm_suggested_match_is_verified_by_embeddings(ctx):
    good = LLMFeedbackAnalysis.model_validate(A("steady_state", "sustained_high_vibration", "flag_fault", "rotor imbalance with strong 1x vibration", matched="F003"))
    bad = LLMFeedbackAnalysis.model_validate(A("motor_startup", "temporary_high_vibration", "observe_before_fault_classification", "startup spin-up transient", matched="F005"))
    with ctx.db.session() as s:
        g, b = ctx.classes.match(s, good), ctx.classes.match(s, bad)
        assert g.matched_code == "F003" and g.llm_match_verified is True
        assert b.llm_match_verified is False and b.matched_code != "F005"          # hallucinated match is not trusted


def test_class_lifecycle_versions_history_and_merge(ctx):
    with ctx.db.session() as s:
        c1 = ctx.classes.create_class(s, "Spin Up Transient", "Brief spin up vibration.", "pending", origin="manual")
        v1 = c1.version
        ctx.classes.activate(s, c1, "maintenance_engineer", "ok")
        c2 = ctx.classes.create_class(s, "Spin Up Transient Event", "Brief spin up vibration event.", "pending", origin="manual")
        ctx.classes.reject(s, c2, "maintenance_engineer", "dup")
        assert c1.version == v1 + 1 and c2.status == "rejected"
        c3 = ctx.classes.create_class(s, "Spin Up", "Spin up.", "active", origin="manual")
        ctx.classes.merge(s, c3, c1, "maintenance_engineer", "same concept")
        assert c3.status == "merged" and c3.merged_into_id == c1.id
        events = [h["event"] for h in ctx.classes.history(s, c1.id)]
        assert events[:2] == ["proposed", "approved"] and "absorbed" in events
        with pytest.raises(ValueError):
            ctx.classes.merge(s, c1, c1, "x", "x")


def test_hierarchy_and_duplicate_pairs(ctx):
    with ctx.db.session() as s:
        rels = ctx.classes.relationships(s)
        assert {(r["relation_type"]) for r in rels} == {"parent_of"} and len(rels) == 3
        ctx.classes.create_class(s, "Bearing Wear Event", "Impulsive vibration from degraded rolling-element bearings.", "active", origin="manual")
        pairs = ctx.classes.duplicate_pairs(s)
        assert pairs and {pairs[0]["a"]["code"], pairs[0]["b"]["code"]} >= {"F002"}
