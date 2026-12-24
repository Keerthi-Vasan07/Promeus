"""Live smoke test: starts a REAL uvicorn server on a throw-away database, exercises REST + WebSocket + the full feedback workflow,
then stops it.   python scripts/live_smoke.py        (exit code 0 = pass)

Feedback analysis uses the offline demo analyzer so the test needs no Ollama; it therefore does NOT exercise real Ollama."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORT = int(os.getenv("SMOKE_PORT", "8011"))
BASE = f"http://127.0.0.1:{PORT}"


def call(path, body=None, method=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method=method or ("POST" if body is not None else "GET"))
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{(tmp / 'smoke.db').as_posix()}", "FEEDBACK_BACKEND": "offline_demo", "LOG_LEVEL": "WARNING", "PYTHONIOENCODING": "utf-8"}
    log = open(tmp / "server.log", "w")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(PORT)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    checks = []

    def check(name, ok, detail=""):
        checks.append(ok)
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))

    try:
        t0 = time.time()
        while time.time() - t0 < 45:
            try:
                call("/api/health")
                break
            except Exception:
                time.sleep(0.5)
        else:
            check("backend startup", False, "did not become healthy in 45 s")
            return 1
        check("backend startup + Alembic migrations + seed", True, f"healthy after {time.time() - t0:.1f} s")
        st = call("/api/system/status")
        check("seed data present", st["counts"]["active_classes"] == 5 and st["counts"]["sensor_events"] >= 58, str(st["counts"]["active_classes"]) + " classes, " + str(st["counts"]["sensor_events"]) + " simulated windows")
        check("frozen model integrity", st["integrity_ok"] is True)
        from websockets.sync.client import connect
        with connect(f"ws://127.0.0.1:{PORT}/ws/live", open_timeout=5) as ws:
            hello = json.loads(ws.recv(timeout=5))
            call("/api/sensors/simulation/step", {})
            msg = json.loads(ws.recv(timeout=5))
            check("WebSocket hello + live telemetry", hello["type"] == "hello" and msg["type"] == "telemetry" and len(msg["data"]["event"]["samples"]) == 128)
            r = call("/api/feedback/submit", {"text": "High vibration during startup is normal. Don't classify every startup vibration as a fault.", "source_id": "maintenance_engineer"})
            got = set()
            for _ in range(12):
                got.add(json.loads(ws.recv(timeout=5)).get("status"))
                if "MEMORY_UPDATED" in got:
                    break
            check("WebSocket feedback events", {"SUBMITTED", "MEMORY_UPDATED"} <= got)
        f = r["feedback"]
        check("feedback workflow end-to-end", f["status"] == "MEMORY_UPDATED" and r["semantic_class"]["code"] == "F006" and r["regression"]["success_after"] > r["regression"]["success_before"],
              f"{f['public_id']} {f['status']}, class {r['semantic_class']['code']}, suite {r['regression']['success_before']:.0%}->{r['regression']['success_after']:.0%}")
        after = None
        for _ in range(60):
            s = call("/api/sensors/simulation/step", {"scenario": "startup_loop"})
            if s["event"]["operating_condition"] == "motor_startup" and s["event"]["edge_label"] == "anomaly":
                after = s
                break
        check("agent uses approved memory; edge label unchanged", bool(after) and after["decision"]["action"] == "observe_before_fault_classification" and after["event"]["edge_label"] == "anomaly")
        check("audit chain intact", call("/api/system/audit?limit=5")["chain"]["ok"] is True)
        check("model hashes unchanged after adaptation", call("/api/evaluation/integrity")["ok"] is True)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
    errs = (tmp / "server.log").read_text(errors="replace").count('"level": "ERROR"')
    check("no ERROR lines in server log", errs == 0, f"{errs} errors")
    print(f"\n{sum(checks)}/{len(checks)} checks passed")
    return 0 if all(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
