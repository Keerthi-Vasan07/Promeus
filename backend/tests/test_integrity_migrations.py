import dataclasses
import json
import shutil

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from backend.config import get_settings
from backend.database.models import Base
from backend.database.session import Database
from backend.evaluation.integrity import hash_artifacts, register_models, verify_models
from backend.services.audit import audit, verify_chain


def test_migrations_create_full_schema_and_match_models(tmp_path):
    db = Database(f"sqlite:///{(tmp_path / 'm.db').as_posix()}")
    assert db.migrate() == "alembic"
    tables = set(inspect(db.engine).get_table_names())
    expected = {"sensor_events", "agent_decisions", "feedback_records", "feedback_analysis", "semantic_classes", "class_proposals", "class_relationships",
                "trust_scores", "validation_results", "agent_memories", "policy_versions", "audit_logs", "experiments", "experiment_metrics", "model_registry"}
    assert expected <= tables and "alembic_version" in tables
    with db.engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diff == [], f"migration is out of sync with models: {diff}"
    db.migrate()                                                              # idempotent


def test_foreign_keys_and_indexes_exist(tmp_path):
    db = Database(f"sqlite:///{(tmp_path / 'fk.db').as_posix()}")
    db.migrate()
    insp = inspect(db.engine)
    assert any(fk["referred_table"] == "feedback_records" for fk in insp.get_foreign_keys("validation_results"))
    assert any(fk["referred_table"] == "semantic_classes" for fk in insp.get_foreign_keys("class_proposals"))
    assert any(ix["column_names"] == ["status"] for ix in insp.get_indexes("semantic_classes"))


def test_model_hashes_verify_and_frozen_models_are_registered(ctx):
    with ctx.db.session() as s:
        rep = verify_models(s, ctx.settings)
    assert rep["ok"] and {m["role"] for m in rep["models"]} == {"edge_model", "foundation_model"} and all(len(m["actual_sha256"]) == 64 for m in rep["models"])


def test_tampering_with_frozen_artifact_is_detected(tmp_path):
    st = get_settings()
    edge, found = tmp_path / "edge.npz", tmp_path / "found.json"
    shutil.copy(st.edge_model_path, edge)
    shutil.copy(st.foundation_artifact_path, found)
    st2 = dataclasses.replace(st, edge_model_path=edge, foundation_artifact_path=found)
    db = Database(f"sqlite:///{(tmp_path / 'i.db').as_posix()}")
    db.migrate()
    with db.session() as s:
        register_models(s, st2)
        assert verify_models(s, st2)["ok"]
    before = hash_artifacts(st2)
    data = json.loads(found.read_text())
    data["safety_rms_g"] = 99.0                                               # an 'adaptation' that edits the foundation artifact
    found.write_text(json.dumps(data))
    with db.session() as s:
        rep = verify_models(s, st2)
    assert not rep["ok"] and [m["name"] for m in rep["models"] if not m["ok"]] == ["foundation_reasoner"] and hash_artifacts(st2) != before


def test_feedback_workflow_never_changes_model_artifacts(ctx, S):
    from backend.services import workflow as wf
    before = hash_artifacts(ctx.settings)
    for k in ("S01", "S06", "S07", "S08", "S09", "S10", "S11", "S12"):
        with ctx.db.session() as s:
            wf.submit_feedback(ctx, s, S[k].text, S[k].source)
    assert hash_artifacts(ctx.settings) == before


def test_audit_chain_detects_tampering(ctx):
    with ctx.db.session() as s:
        audit(s, "a", "x.y", "t", 1, "one"); audit(s, "a", "x.y", "t", 2, "two")
        assert verify_chain(s)["ok"]
    with ctx.db.session() as s:
        from backend.database.models import AuditLog
        row = s.query(AuditLog).filter_by(message="one").one()
        row.message = "tampered"
    with ctx.db.session() as s:
        rep = verify_chain(s)
        assert not rep["ok"] and rep["first_bad_id"] is not None
