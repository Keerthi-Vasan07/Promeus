"""Generate docs/api.md (from the FastAPI OpenAPI schema) and docs/database.md (from SQLAlchemy metadata).   python scripts/gen_docs.py"""
import dataclasses
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.config import get_settings  # noqa: E402
from backend.database.models import Base  # noqa: E402
from backend.main import create_app  # noqa: E402

DESC = {
    ("GET", "/api/health"): "Liveness + database ping.",
    ("GET", "/api/system/status"): "Everything the overview dashboard needs: component health, counts, active policy, frozen-model integrity, recent audit activity.",
    ("GET", "/api/system/audit"): "Latest audit-log entries plus hash-chain verification result.",
    ("POST", "/api/sensors/telemetry"): "Ingest one 128-sample window + scalars from a device or script; runs the edge pipeline and (optionally) the agent. `device_label` makes the on-device result authoritative; `is_simulated` must be true for replayed data.",
    ("GET", "/api/sensors/latest"): "Latest sensor event (with samples) and its agent decision.",
    ("GET", "/api/sensors/history"): "Paged sensor events (without raw samples); optional `condition` filter.",
    ("GET", "/api/sensors/simulation/status"): "Simulator state (always labelled as simulation).",
    ("POST", "/api/sensors/simulation/start"): "Start the background telemetry SIMULATION (scenario, injected fault, interval).",
    ("POST", "/api/sensors/simulation/stop"): "Stop the simulation.",
    ("POST", "/api/sensors/simulation/step"): "Generate exactly one simulated window, process it and return event + decision (also pushed over the WebSocket).",
    ("GET", "/api/sensors/benchmark"): "Host-CPU benchmark of the edge pipeline plus computed model footprint. Not an MCU measurement.",
    ("POST", "/api/agent/decide"): "Ask the agent to decide on an existing sensor event or on a freshly simulated window.",
    ("GET", "/api/agent/history"): "Recorded agent decisions (action, explanation, tools, retrieved memory, applied rules).",
    ("GET", "/api/agent/status"): "Agent status, active policy, frozen foundation-model info, tools and decision statistics.",
    ("POST", "/api/feedback/submit"): "Submit natural-language feedback; with `auto_process` runs analysis -> class matching -> validation -> memory/policy update -> regression -> rollback if needed.",
    ("POST", "/api/feedback/analyze"): "(Re-)run Ollama analysis + semantic class matching for an existing feedback (e.g. after Ollama was unavailable).",
    ("GET", "/api/feedback/history"): "Feedback records with intent, class and status.",
    ("GET", "/api/feedback/sources"): "Feedback sources with kind, base trust and authorisation.",
    ("GET", "/api/feedback/llm-status"): "Feedback-model availability, vocabulary and lifecycle.",
    ("GET", "/api/feedback/{feedback_id}"): "Full detail: record, analysis, structured JSON, class, proposal, validation stages, trust, regression, timeline.",
    ("GET", "/api/classes"): "Classes, relationships, proposals, duplicate pairs and thresholds.",
    ("POST", "/api/classes/propose"): "Manually propose a class (pending; semantic duplicates are refused).",
    ("GET", "/api/classes/{class_id}"): "Class detail: versioned history, relationships, similar classes, source feedback.",
    ("POST", "/api/classes/{class_id}/approve"): "Approve a pending class (authorised approver required, else 403).",
    ("POST", "/api/classes/{class_id}/reject"): "Reject a pending class (authorised approver required).",
    ("POST", "/api/classes/{class_id}/merge"): "Merge a duplicate class into another active class (authorised approver required); memories are re-linked.",
    ("POST", "/api/validation/run"): "Run the validation pipeline (and, if approved, apply + regression + rollback) for an analysed feedback.",
    ("GET", "/api/validation/history"): "Validated feedback with decision, stages, trust and regression results.",
    ("GET", "/api/validation/config"): "Active validation parameters and safety constraints.",
    ("GET", "/api/memory"): "Short-term, long-term, validated observations, semantic knowledge, feedback history and the active policy.",
    ("GET", "/api/memory/versions"): "All policy versions (immutable snapshots) with status and rollback info.",
    ("POST", "/api/memory/update"): "Manual structured memory update; runs through the same validation pipeline.",
    ("POST", "/api/memory/rollback"): "Roll back the active (or given) policy version; restores superseded memories and deprecates classes created by it.",
    ("POST", "/api/memory/consolidate"): "Summarise short-term decisions into long-term memory.",
    ("GET", "/api/evaluation/metrics"): "Live measurements, model integrity, latest experiment and edge benchmark.",
    ("POST", "/api/evaluation/run"): "Run experiments A-D in isolated databases (scripted synthetic scenarios, or `llm_mode=live` with a real Ollama).",
    ("GET", "/api/evaluation/experiments"): "Stored experiments.",
    ("GET", "/api/evaluation/experiments/{exp_id}"): "One experiment with all metrics, trajectories and per-scenario outcomes.",
    ("GET", "/api/evaluation/integrity"): "Verify SHA-256 hashes of the frozen edge model and foundation artifact.",
    ("GET", "/api/evaluation/regressions"): "Regression runs of live updates.",
}

TABLE_DOC = {
    "sensor_events": "Telemetry windows with edge prediction, features and inferred operating condition (simulated or external).",
    "agent_decisions": "Every agent decision with explanation, tools, retrieved memory and applied rules.",
    "feedback_sources": "Who may submit feedback: kind, base trust, authorisation, approval history.",
    "feedback_records": "Original feedback, status (lifecycle), trust, decision and resulting memory/policy.",
    "feedback_analysis": "Parsed LLM output per attempt: backend, model, latency, structured fields, class match, conflicts.",
    "semantic_classes": "Semantic knowledge classes (separate from the edge model's labels), versioned, with embeddings.",
    "class_history": "Versioned snapshots of every class change.",
    "class_proposals": "Pending/decided class proposals and their nearest existing class.",
    "class_relationships": "parent_of / similar_to / merged_into relations between classes.",
    "trust_scores": "Trust score and all components per validation.",
    "validation_results": "One row per validation stage per run.",
    "regression_runs": "Regression test results per applied update, including regressed/fixed task ids.",
    "agent_memories": "Short-term, long-term, validated-observation memories (status-tracked, linked to feedback and policy version).",
    "policy_versions": "Immutable versioned policy snapshots with parent link, reason and rollback info.",
    "audit_logs": "Hash-chained audit trail.",
    "experiments": "Experiment runs (dataset label, LLM mode, integrity before/after).",
    "experiment_metrics": "Per-configuration metrics (NULL = not measured).",
    "model_registry": "Frozen artifacts with SHA-256.",
}


def api_md() -> str:
    st = dataclasses.replace(get_settings(), database_url=f"sqlite:///{(Path(tempfile.mkdtemp()) / 'doc.db').as_posix()}", log_level="ERROR")
    spec = create_app(st).openapi()
    out = ["# API reference\n", "_Generated by `scripts/gen_docs.py` from the running FastAPI schema. Interactive docs: `http://127.0.0.1:8000/docs`._\n",
           "**Errors:** `404` unknown id/source, `403` unauthorised approver, `400` rule violation (e.g. already finalised, baseline rollback, semantic duplicate), `422` request validation.\n",
           "**WebSocket** `ws://127.0.0.1:8000/ws/live` (proxied at `/ws/live` by the dashboard): first message `hello`; then `telemetry` (event + agent decision), `feedback` (id, status), `policy` (rollback), `simulation`. Send `ping` to receive `pong`.\n"]
    groups: dict[str, list] = {}
    for path, methods in spec["paths"].items():
        for m, op in methods.items():
            groups.setdefault(op.get("tags", ["other"])[0], []).append((m.upper(), path, op))
    for tag in ["system", "sensors", "agent", "feedback", "classes", "validation", "memory", "evaluation"]:
        out.append(f"\n## {tag.capitalize()}\n\n| Method | Path | Description |\n|---|---|---|")
        for m, p, op in sorted(groups.get(tag, []), key=lambda x: (x[1], x[0])):
            out.append(f"| `{m}` | `{p}` | {DESC.get((m, p), op.get('summary', ''))} |")
    out.append("\n## Request bodies\n")
    for name, sch in sorted(spec["components"]["schemas"].items()):
        if name in ("HTTPValidationError", "ValidationError"):
            continue
        props = ", ".join(f"`{k}`" + ("*" if k in sch.get("required", []) else "") for k in sch.get("properties", {}))
        out.append(f"- **{name}**: {props}")
    out.append("\n(* required)")
    return "\n".join(out) + "\n"


def db_md() -> str:
    out = ["# Database schema\n", "_Generated by `scripts/gen_docs.py` from the SQLAlchemy models (migration `0001_initial_schema`, Alembic)._\n",
           "SQLite is the local default; PostgreSQL is supported through `DATABASE_URL` (see README). JSON columns are used only for document-shaped payloads "
           "(raw sample windows, embeddings, raw/parsed LLM output, policy snapshots, tool results). Four back-references are deliberately *soft* integer references "
           "(`feedback_records.memory_id`, `feedback_records.policy_version_id`, `policy_versions.feedback_id`, `semantic_classes.source_feedback_id`) to avoid circular foreign keys.\n"]
    for t in Base.metadata.sorted_tables:
        out.append(f"\n## `{t.name}`\n\n{TABLE_DOC.get(t.name, '')}\n\n| Column | Type | Null | Key / reference |\n|---|---|---|---|")
        for c in t.columns:
            ref = ", ".join(f"FK → {fk.column.table.name}.{fk.column.name}" for fk in c.foreign_keys)
            key = ("PK" if c.primary_key else "") + (", " if c.primary_key and ref else "") + ref + (" · indexed" if c.index else "") + (" · unique" if c.unique else "")
            out.append(f"| `{c.name}` | {str(c.type)} | {'yes' if c.nullable else 'no'} | {key.strip(' ·,')} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    (ROOT / "docs" / "api.md").write_text(api_md(), encoding="utf-8")
    (ROOT / "docs" / "database.md").write_text(db_md(), encoding="utf-8")
    print("wrote docs/api.md, docs/database.md")
