"""Exercise a throw-away backend (scripted LLM, simulated telemetry) and dump REAL API responses as frontend test fixtures.

    python scripts/export_fixtures.py
"""
import dataclasses
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend.config import get_settings  # noqa: E402
from backend.database.session import Database  # noqa: E402
from backend.evaluation.scenarios import SCENARIOS, build_script  # noqa: E402
from backend.feedback.offline import ScriptedLLM  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.services.context import build_context  # noqa: E402

OUT = ROOT / "frontend" / "src" / "test" / "fixtures.json"


def main() -> None:
    tmp = Path(tempfile.mkdtemp()) / "fixtures.db"
    st = dataclasses.replace(get_settings(), database_url=f"sqlite:///{tmp.as_posix()}", feedback_backend="offline_demo", log_level="ERROR")
    db = Database(st.database_url)
    db.migrate()
    ctx = build_context(st, db=db, llm=ScriptedLLM(build_script()))
    fx: dict = {}
    with TestClient(create_app(st, ctx=ctx)) as c:
        for s in SCENARIOS:
            c.post("/api/feedback/submit", json={"text": s.text, "source_id": s.source})
        for scenario in ("startup_loop", "motor_cycle"):
            for _ in range(6):
                c.post("/api/sensors/simulation/step", json={"scenario": scenario})
        c.post("/api/agent/decide", json={"phase": "startup"})
        c.post("/api/memory/consolidate")
        fx["POST /api/evaluation/run"] = c.post("/api/evaluation/run", json={"name": "fixture run"}).json()
        gets = ["/api/health", "/api/system/status", "/api/system/audit?limit=25", "/api/sensors/latest", "/api/sensors/history", "/api/sensors/simulation/status",
                "/api/sensors/benchmark", "/api/agent/status", "/api/agent/history", "/api/feedback/history", "/api/feedback/sources", "/api/feedback/llm-status",
                "/api/classes", "/api/validation/history", "/api/validation/config", "/api/memory", "/api/memory/versions", "/api/evaluation/metrics",
                "/api/evaluation/experiments", "/api/evaluation/regressions"]
        for g in gets:
            fx["GET " + g.split("?")[0]] = c.get(g).json()
        for i in range(1, len(SCENARIOS) + 1):
            r = c.get(f"/api/feedback/{i}")
            if r.status_code == 200:
                fx[f"GET /api/feedback/{i}"] = r.json()
        for i in range(1, 12):
            r = c.get(f"/api/classes/{i}")
            if r.status_code == 200:
                fx[f"GET /api/classes/{i}"] = r.json()
        fx["GET /api/evaluation/experiments/1"] = c.get("/api/evaluation/experiments/1").json()
        fx["POST /api/sensors/simulation/step"] = c.post("/api/sensors/simulation/step", json={}).json()
        fx["POST /api/feedback/submit"] = c.get("/api/feedback/1").json()
        fx["POST /api/agent/decide"] = c.post("/api/agent/decide", json={"phase": "steady"}).json()
        fx["POST /api/sensors/simulation/start"] = c.get("/api/sensors/simulation/status").json()
        fx["POST /api/sensors/simulation/stop"] = c.get("/api/sensors/simulation/status").json()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(fx))
    statuses = {k: v["feedback"]["status"] for k, v in fx.items() if k.startswith("GET /api/feedback/") and isinstance(v, dict) and "feedback" in v}
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB, {len(fx)} responses)")
    print("feedback statuses:", statuses)


if __name__ == "__main__":
    main()
