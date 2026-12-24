import time

from backend.edge.simulator import MotorSimulator
from backend.feedback.offline import OfflineDemoLLM, UnavailableLLM
from backend.main import create_app
from backend.tests.conftest import make_ctx
from fastapi.testclient import TestClient

STARTUP = "High vibration during startup can be a normal transient condition. Do not immediately classify it as a fault."


# ----------------------------------------------------------------------------- basic API contract
def test_health_status_and_docs(client):
    assert client.get("/api/health").json()["status"] == "ok"
    st = client.get("/api/system/status").json()
    assert st["counts"]["active_classes"] == 5 and st["integrity_ok"] is True and st["policy"]["version"] == 1
    assert st["health"]["ollama"]["is_real"] is False and st["health"]["foundation"]["frozen"] is True
    assert client.get("/openapi.json").status_code == 200 and client.get("/docs").status_code == 200


def test_sensor_endpoints(client):
    w = MotorSimulator(4).window("steady")
    body = {**w.to_payload(), "source": "external-test"}
    r = client.post("/api/sensors/telemetry", json=body)
    assert r.status_code == 200 and r.json()["event"]["operating_condition"] == "steady_state" and r.json()["decision"]["action"] in ("continue_monitoring", "flag_fault")
    assert client.post("/api/sensors/telemetry", json={**body, "samples": [0.0] * 10}).status_code == 422
    assert client.post("/api/sensors/telemetry", json={**body, "rpm": -5}).status_code == 422
    dev = client.post("/api/sensors/telemetry", json={**body, "device_label": "anomaly", "device_score": 0.9}).json()
    assert dev["event"]["inference_source"] == "device" and dev["event"]["edge_label"] == "anomaly"
    latest = client.get("/api/sensors/latest").json()
    assert len(latest["event"]["samples"]) == 128 and latest["decision"]
    h = client.get("/api/sensors/history", params={"limit": 5}).json()
    assert len(h["items"]) == 5 and "samples" not in h["items"][0] and h["total"] >= 58
    assert client.get("/api/sensors/benchmark", params={"runs": 20}).json()["measured_on"].startswith("host CPU")


def test_simulation_start_stop_produces_live_events(client):
    r = client.post("/api/sensors/simulation/start", json={"scenario": "startup_loop", "interval_s": 0.2}).json()
    assert r["running"] and r["is_simulation"] and "SIMULATION" in r["notice"]
    time.sleep(1.0)
    n = client.get("/api/sensors/simulation/status").json()["ticks"]
    assert n >= 2
    assert not client.post("/api/sensors/simulation/stop").json()["running"]
    assert client.post("/api/sensors/simulation/start", json={"scenario": "nope"}).status_code == 400


def test_agent_endpoints(client):
    d = client.post("/api/agent/decide", json={"phase": "startup"}).json()
    assert d["decision"]["operating_condition"] == "motor_startup" and d["decision"]["explanation"]
    assert client.post("/api/agent/decide", json={"sensor_event_id": 99999}).status_code == 404
    assert client.get("/api/agent/history", params={"limit": 3}).json()["items"]
    a = client.get("/api/agent/status").json()
    assert a["foundation"]["frozen"] and "spectrum_analysis" in a["tools_available"]


def test_feedback_class_validation_memory_endpoints(client):
    r = client.post("/api/feedback/submit", json={"text": STARTUP, "source_id": "maintenance_engineer"})
    assert r.status_code == 200
    fb = r.json()["feedback"]
    assert fb["public_id"] == "FB_001"
    ctx_script = client.app.state.ctx.llm.script
    ctx_script[STARTUP] = ctx_script.get(STARTUP)                                  # (scripted analysis is keyed by exact text)
    assert fb["status"] == "MEMORY_UPDATED"
    assert client.get(f"/api/feedback/{fb['id']}").json()["structured_result"]["proposed_class"]["class_id"] == "F006"
    assert client.get("/api/feedback/history").json()["items"][0]["class_code"] == "F006"
    classes = client.get("/api/classes").json()
    assert {c["code"] for c in classes["classes"]} >= {"F001", "F006"} and classes["thresholds"]["duplicate"] > classes["thresholds"]["match"]
    c = client.get("/api/classes/6").json()
    assert [h["event"] for h in c["history"]] == ["proposed", "approved"] and c["feedback"][0]["public_id"] == "FB_001"
    assert client.get("/api/classes/999").status_code == 404
    v = client.get("/api/validation/history").json()
    assert v["summary"]["approved"] == 1 and [s["stage"] for s in v["items"][0]["stages"]][-1] == "regression"
    assert client.get("/api/validation/config").json()["config"]["trust_threshold"] == 0.7
    mem = client.get("/api/memory").json()
    assert len(mem["validated_observations"]) == 1 and mem["policy"]["version"] == 2 and mem["semantic_knowledge"]
    assert [x["version"] for x in client.get("/api/memory/versions").json()["items"]] == [2, 1]
    assert client.post("/api/memory/rollback", json={"actor": "maintenance_engineer", "reason": "test"}).json()["active_version"] == 1
    assert client.post("/api/memory/rollback", json={}).status_code == 400            # baseline cannot be rolled back


def test_class_governance_authorisation_and_duplicate_guard(client):
    assert client.post("/api/classes/propose", json={"name": "Bearing Wear Event", "description": "Impulsive vibration from degraded rolling-element bearings.", "proposer_id": "operator_1"}).status_code == 400
    p = client.post("/api/classes/propose", json={"name": "Gearbox Whine", "description": "Tonal noise from gear mesh.", "parent_code": "F001", "proposer_id": "operator_1"}).json()
    cid = p["class"]["id"]
    assert p["class"]["status"] == "pending"
    assert client.post(f"/api/classes/{cid}/approve", json={"approver_id": "operator_1"}).status_code == 403
    assert client.post(f"/api/classes/{cid}/approve", json={"approver_id": "ghost"}).status_code == 404
    assert client.post(f"/api/classes/{cid}/approve", json={"approver_id": "maintenance_engineer", "reason": "ok"}).json()["status"] == "active"
    assert client.post(f"/api/classes/{cid}/reject", json={"approver_id": "maintenance_engineer"}).status_code == 400
    m = client.post(f"/api/classes/{cid}/merge", json={"approver_id": "maintenance_engineer", "into_id": 2}).json()
    assert m["merged"]["status"] == "merged"


def test_memory_update_endpoint_and_validation_errors(client):
    body = {"condition": "motor_startup", "observation": "temporary_high_vibration", "recommended_behavior": "observe_before_fault_classification", "reason": "r", "source_id": "operator_1"}
    assert client.post("/api/memory/update", json=body).json()["feedback"]["status"] == "PENDING_CONFIRMATION"
    assert client.post("/api/memory/update", json={**body, "source_id": "maintenance_engineer"}).json()["feedback"]["status"] == "MEMORY_UPDATED"
    assert client.post("/api/memory/update", json={**body, "observation": "bogus"}).status_code == 422
    assert client.post("/api/feedback/submit", json={"text": "ok text", "source_id": "ghost"}).status_code == 404
    assert client.post("/api/validation/run", json={"feedback_id": 1}).status_code == 400          # already finalised
    assert client.post("/api/feedback/analyze", json={"feedback_id": 9999}).status_code == 404


def test_audit_log_and_chain_verification(client):
    client.post("/api/feedback/submit", json={"text": STARTUP, "source_id": "maintenance_engineer"})
    a = client.get("/api/system/audit").json()
    assert a["chain"]["ok"] and a["chain"]["entries"] > 5 and any(i["action"] == "policy.activated" for i in a["items"])


# ----------------------------------------------------------------------------- websocket
def test_websocket_streams_telemetry_and_feedback_events(client):
    with client.websocket_connect("/ws/live") as ws:
        assert ws.receive_json()["type"] == "hello"
        client.post("/api/sensors/simulation/step", json={})
        msg = ws.receive_json()
        assert msg["type"] == "telemetry" and len(msg["data"]["event"]["samples"]) == 128 and msg["data"]["decision"]["action"]
        client.post("/api/feedback/submit", json={"text": STARTUP, "source_id": "maintenance_engineer"})
        kinds = set()
        for _ in range(12):
            m = ws.receive_json()
            kinds.add(m["type"] + ":" + str(m.get("status", m.get("action", ""))))
            if "feedback:MEMORY_UPDATED" in kinds:
                break
        assert {"feedback:SUBMITTED", "feedback:MEMORY_UPDATED"} <= kinds
        ws.send_text("ping")
        assert ws.receive_json()["type"] == "pong"


# ----------------------------------------------------------------------------- full end-to-end workflow
def test_full_end_to_end_workflow_startup_scenario(client):
    """Steps 1-14: simulate -> edge -> agent -> feedback -> Ollama(analysis) -> class -> validation -> memory/policy -> regression -> dashboard data."""
    def startup_action():
        for _ in range(40):                                                         # find a startup window the frozen edge model flags
            r = client.post("/api/sensors/simulation/step", json={"scenario": "startup_loop"}).json()
            if r["event"]["operating_condition"] == "motor_startup" and r["event"]["edge_label"] == "anomaly":
                return r
        raise AssertionError("no anomalous startup window produced")
    before = startup_action()
    assert before["decision"]["action"] == "flag_fault"                                 # 1-5: frozen edge flags the startup transient, agent follows
    fb = client.post("/api/feedback/submit", json={"text": STARTUP, "source_id": "maintenance_engineer"}).json()   # 6-12
    assert fb["analysis"]["status"] == "ok" and fb["analysis"]["intent"] == "correction" and fb["analysis"]["condition"] == "motor_startup"
    assert fb["semantic_class"]["code"] == "F006" and fb["feedback"]["status"] == "MEMORY_UPDATED"
    assert fb["regression"]["success_after"] > fb["regression"]["success_before"] and not fb["regression"]["regression_detected"]       # 12-13
    after = startup_action()
    assert after["decision"]["action"] == "observe_before_fault_classification" and after["decision"]["applied_rule_ids"]
    assert after["event"]["edge_label"] == "anomaly"                                    # the frozen edge model's label is NOT rewritten
    status = client.get("/api/system/status").json()                                    # 14: dashboard data reflects the whole workflow
    assert status["counts"]["approved"] == 1 and status["counts"]["memory_updates"] == 1 and status["policy"]["version"] == 2 and status["integrity_ok"]
    assert [a["action"] for a in client.get("/api/system/audit").json()["items"][:1]]


def test_offline_demo_backend_runs_the_same_pipeline(tmp_path):
    ctx = make_ctx(tmp_path, llm=OfflineDemoLLM(), name="demo.db")
    with TestClient(create_app(ctx.settings, ctx=ctx)) as c:
        r = c.post("/api/feedback/submit", json={"text": "High vibration during startup is normal. Don't classify every startup vibration as a fault.", "source_id": "maintenance_engineer"}).json()
        assert r["analysis"]["backend"] == "offline_demo" and r["analysis"]["real_ollama"] is False
        assert r["feedback"]["status"] == "MEMORY_UPDATED" and r["analysis"]["behavior"] == "observe_before_fault_classification"


def test_ollama_down_then_recovered_end_to_end(tmp_path):
    ctx = make_ctx(tmp_path, llm=UnavailableLLM(), name="down.db")
    with TestClient(create_app(ctx.settings, ctx=ctx)) as c:
        assert c.get("/api/feedback/llm-status").json()["available"] is False
        r = c.post("/api/feedback/submit", json={"text": STARTUP, "source_id": "maintenance_engineer"}).json()
        assert r["feedback"]["status"] == "ANALYSIS_PENDING"
        assert c.post("/api/sensors/simulation/step", json={}).status_code == 200            # everything else still works
        assert c.get("/api/system/status").json()["counts"]["pending"] == 1
        ctx.llm = ctx.analyzer.llm = OfflineDemoLLM()                                         # service restored
        again = c.post("/api/feedback/analyze", json={"feedback_id": r["feedback"]["id"]}).json()
        assert again["analysis"]["status"] == "ok" and again["feedback"]["status"] in ("CLASS_PROPOSED", "CLASS_MATCHED")
        done = c.post("/api/validation/run", json={"feedback_id": r["feedback"]["id"]}).json()
        assert done["feedback"]["status"] == "MEMORY_UPDATED"


def test_experiment_api(client):
    r = client.post("/api/evaluation/run", json={"name": "api test"}).json()
    m = r["metrics"]
    assert set(m) == {"A_baseline", "B_unrestricted", "C_validated", "D_validated_rollback"}
    assert r["experiment"]["integrity_ok"] is True and r["experiment"]["dataset_label"] == "synthetic_scripted_v1"
    assert m["D_validated_rollback"]["task_success_rate"]["value"] > m["A_baseline"]["task_success_rate"]["value"]
    assert m["D_validated_rollback"]["task_success_rate"]["value"] >= m["C_validated"]["task_success_rate"]["value"] > m["B_unrestricted"]["task_success_rate"]["value"]
    assert m["B_unrestricted"]["incorrect_feedback_rejection_rate"]["value"] == 0.0 and m["D_validated_rollback"]["incorrect_feedback_rejection_rate"]["value"] == 1.0
    assert m["D_validated_rollback"]["rollback_count"]["value"] == 1 and m["C_validated"]["rollback_count"]["value"] == 0
    o = m["D_validated_rollback"]["ollama_latency_ms_mean"]
    assert o["value"] is None and o["measured"] is False and "not measured" in o["note"]            # no fabricated Ollama latency
    assert client.post("/api/evaluation/run", json={"llm_mode": "live"}).status_code == 400            # live mode needs a real Ollama
    assert client.get("/api/evaluation/experiments").json()["items"][0]["status"] == "completed"
    met = client.get("/api/evaluation/metrics").json()
    assert met["integrity"]["ok"] and met["latest_experiment"] and met["live"]["ollama_calls"] == 0
    assert client.get("/api/evaluation/integrity").json()["ok"]
    assert client.get("/api/evaluation/experiments/9999").status_code == 404
    live_state = client.get("/api/system/status").json()
    assert live_state["counts"]["sensor_events"] >= 58 and live_state["counts"]["feedback_total"] == 0      # experiments never touch live data
