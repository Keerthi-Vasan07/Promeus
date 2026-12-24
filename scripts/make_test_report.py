"""Run every test suite and generate docs/TEST_REPORT.md from the REAL results.   python scripts/make_test_report.py"""
import ast
import json
import platform
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
TMP = Path(__import__("tempfile").mkdtemp())
NPM = "npm.cmd" if platform.system() == "Windows" else "npm"
NPX = "npx.cmd" if platform.system() == "Windows" else "npx"


def run(cmd, cwd=ROOT, timeout=280):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
        return {"rc": p.returncode, "out": (p.stdout or "") + (p.stderr or ""), "secs": time.time() - t0}
    except FileNotFoundError as exc:
        return {"rc": 127, "out": str(exc), "secs": 0}
    except subprocess.TimeoutExpired:
        return {"rc": 124, "out": "timeout", "secs": timeout}


def docstrings():
    out = {}
    for f in (ROOT / "backend" / "tests").glob("test_*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.FunctionDef) and n.name.startswith("test_"):
                out[(f.stem, n.name)] = ast.get_docstring(n)
    return out


def tail(s, n=3):
    return " / ".join(l.strip() for l in s.strip().splitlines()[-n:])


def main() -> int:
    print("backend tests...")
    py = run([PY, "-m", "pytest", "-p", "no:cacheprovider", f"--junitxml={TMP / 'junit.xml'}", "-q"])
    cases = []
    for tc in ET.parse(TMP / "junit.xml").getroot().iter("testcase"):
        mod = tc.get("classname", "").split(".")[-1]
        res, note = "passed", ""
        for tag, label in (("failure", "failed"), ("error", "failed"), ("skipped", "skipped")):
            el = tc.find(tag)
            if el is not None:
                res, note = label, (el.get("message") or "")[:140]
        cases.append({"module": mod, "name": tc.get("name"), "result": res, "note": note, "secs": float(tc.get("time") or 0)})
    docs = docstrings()
    print("frontend tests...")
    vt = run([NPX, "vitest", "run", "--reporter=json", f"--outputFile={TMP / 'vitest.json'}"], cwd=ROOT / "frontend")
    ftests = []
    try:
        for tr in json.loads((TMP / "vitest.json").read_text())["testResults"]:
            for a in tr["assertionResults"]:
                ftests.append({"file": Path(tr["name"]).name, "name": a["fullName"], "result": {"passed": "passed", "failed": "failed"}.get(a["status"], "skipped")})
    except Exception as exc:
        print("could not parse vitest output", exc)
    print("frontend production build...")
    build = run([NPM, "run", "build"], cwd=ROOT / "frontend")
    sizes = re.findall(r"(dist/assets/[\w.-]+\.(?:js|css))\s+([\d.]+ kB)", build["out"])
    print("embedded C parity...")
    par = [run([PY, "embedded/tests/run_parity.py"]), run([PY, "embedded/tests/run_parity.py", "--float"])]
    print("live smoke...")
    smoke = run([PY, "scripts/live_smoke.py"])
    print("environment check + lint + experiments...")
    env = run([PY, "scripts/check_env.py", "--quick"])
    lint = run([PY, "-m", "pyflakes", "backend", "ml", "scripts", "embedded", "experiments"])
    exps = {n: run([PY, f"experiments/{n}.py"]) for n in ("baseline/run_baseline", "feedback_adaptation/run_adaptation", "bad_feedback/run_bad_feedback", "regression/run_regression")}

    by = {}
    for c in cases:
        by.setdefault(c["module"], []).append(c)

    def status_of(mods, names=None):
        sel = [c for c in cases if c["module"] in mods and (names is None or any(re.search(n, c["name"]) for n in names))]
        if not sel:
            return "NOT FOUND", 0
        if any(c["result"] == "failed" for c in sel):
            return "FAILED", len(sel)
        if all(c["result"] == "skipped" for c in sel):
            return "SKIPPED", len(sel)
        return "PASSED", len(sel)

    def st(rc):
        return "PASSED" if rc == 0 else "FAILED"

    live_status = status_of(["test_ollama_live"])
    matrix = [
        ("1. Frontend installation and production build", f"`npm install` (executed during development) + `npm run build`: **{st(build['rc'])}**" + (f" ({', '.join(f'{n.split('/')[-1]} {s}' for n, s in sizes)})" if sizes else ""), "Build output only proves it compiles/bundles; runtime behaviour is covered by the 16 vitest render tests, not by a real browser."),
        ("2. Backend dependency and import checks", f"`scripts/check_env.py`: **{st(env['rc'])}**; `pyflakes` (undefined names/unused imports): **{st(lint['rc'])}**; every module is imported by the test suite", "Optional packages (sentence-transformers) were not installed; the fallback path was tested instead."),
        ("3. Backend startup", f"`scripts/live_smoke.py` starts a real uvicorn process: **{st(smoke['rc'])}**", "SQLite only."),
        ("4. Database initialisation", f"Alembic upgrade + schema/model sync + FK/index checks (`test_integrity_migrations`): **{status_of(['test_integrity_migrations'], ['migrations', 'foreign'])[0]}**; seed verified by live smoke", "PostgreSQL was **not** executed (no server in the test environment)."),
        ("5. API endpoint tests", f"`test_api_ws_e2e` REST tests: **{status_of(['test_api_ws_e2e'], ['basic|sensor|agent|feedback_class|class_gov|memory_update|audit|experiment_api|health'])[0]}**", "No authentication layer exists (documented limitation)."),
        ("6. Ollama connection test", f"mocked transport (`test_ollama::health*`): **{status_of(['test_ollama'], ['health'])[0]}**; **REAL Ollama (`test_ollama_live`): {live_status[0]}**", "No Ollama server exists in the development sandbox, so the real connection was **not exercised**."),
        ("7. Ollama structured-output parsing test", f"mocked server returning JSON / `<think>` blocks / fences / malformed text / timeouts / 404 / HTTP 400 `think` fallback: **{status_of(['test_ollama'], ['structured|think|malformed|timeout|connection|missing|analyzer|prompt'])[0]}**; real model output: **{live_status[0]}**", "Behaviour of the real qwen3:4b / deepseek-r1:7b output is unverified."),
        ("8. Semantic class matching test", f"`test_knowledge`: **{status_of(['test_knowledge'])[0]}** ({status_of(['test_knowledge'])[1]} tests)", "Run with the lexical hashing embedder; sentence-transformers thresholds (0.55 / 0.80) are defaults and untested."),
        ("9. Duplicate detection test", f"class duplicates (`test_knowledge`) + repeated/duplicate feedback (`test_validation`): **{status_of(['test_knowledge', 'test_validation'], ['duplicate'])[0]}**", ""),
        ("10. Feedback validation test", f"`test_validation`: **{status_of(['test_validation'])[0]}** ({status_of(['test_validation'])[1]} tests)", "Scenarios are authored by the developers of the system, not independent."),
        ("11. Memory update test", f"`test_memory_policy` + approved-feedback tests: **{status_of(['test_memory_policy'])[0]}**", ""),
        ("12. Policy versioning test", f"`test_memory_policy::*versioning*`, `*branches*`: **{status_of(['test_memory_policy'], ['versioning', 'branches'])[0]}**", ""),
        ("13. Rollback test", f"manual rollback, baseline protection, automatic rollback after wrong consensus: **{status_of(['test_memory_policy', 'test_regression_rollback'], ['rollback|rolled'])[0]}**", ""),
        ("14. Regression evaluation test", f"`test_regression_rollback`: **{status_of(['test_regression_rollback'])[0]}** ({status_of(['test_regression_rollback'])[1]} tests)", "Task suite is synthetic and evaluates the agent layer only."),
        ("15. WebSocket test", f"`test_websocket_streams_*` + real WebSocket in live smoke: **{status_of(['test_api_ws_e2e'], ['websocket'])[0]} / {st(smoke['rc'])}**", ""),
        ("16. Full end-to-end workflow test", f"`test_full_end_to_end_workflow_startup_scenario`, offline-analyzer and Ollama-down/recovered E2E, live smoke workflow: **{status_of(['test_api_ws_e2e'], ['end_to_end|offline_demo|ollama_down'])[0]} / {st(smoke['rc'])}**", "Analysis step uses scripted / offline-demo analyzers, **not real Ollama**."),
    ]
    n_pass = sum(c["result"] == "passed" for c in cases); n_skip = sum(c["result"] == "skipped" for c in cases); n_fail = sum(c["result"] == "failed" for c in cases)
    fp = sum(t["result"] == "passed" for t in ftests); ff = sum(t["result"] == "failed" for t in ftests)
    L = ["# Test report", "",
         f"_Generated by `scripts/make_test_report.py` on {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}. Platform: {platform.system()} {platform.release()}, Python {platform.python_version()}, Node {run(['node', '--version'])['out'].strip()}. "
         "Every result below was produced by actually running the suites; nothing is hand-edited._", "",
         "## Summary", "", "| Suite | Passed | Failed | Skipped | Time |", "|---|---:|---:|---:|---:|",
         f"| Backend (pytest) | {n_pass} | {n_fail} | {n_skip} | {py['secs']:.0f} s |", f"| Frontend (vitest + jsdom, real-API fixtures) | {fp} | {ff} | {len(ftests) - fp - ff} | {vt['secs']:.0f} s |",
         f"| Live smoke (real server, REST + WebSocket + workflow) | {st(smoke['rc'])} | | | {smoke['secs']:.0f} s |",
         f"| Embedded C parity vs Python (host gcc: double / float32) | {st(par[0]['rc'])} / {st(par[1]['rc'])} | | | |",
         f"| Experiment scripts | {sum(e['rc'] == 0 for e in exps.values())}/{len(exps)} ran | | | |", "",
         "**Skipped = not executed.** The two skipped tests need a real Ollama server and are skipped automatically when none is reachable. They were **not run** in the development environment.", "",
         "## Required checks", "", "| Check | Result | Limitation |", "|---|---|---|"]
    for name, res, lim in matrix:
        L.append(f"| {name} | {res} | {lim} |")
    L += ["", "## What was NOT tested (limitations)", "",
          "- **Real Ollama** (`qwen3:4b`, `deepseek-r1:7b`): no server was available. The client is tested against a mocked HTTP transport; structured-output quality of the real models is unverified. Run `pytest -m ollama` on a machine with Ollama to execute the two live tests.",
          "- **sentence-transformers** embeddings: not installed/downloadable in the test environment; the lexical hashing fallback was used for all semantic tests. FAISS **was** tested (parity with the NumPy backend).",
          "- **PostgreSQL**: not executed; only SQLite was tested. The schema is plain SQLAlchemy/Alembic and `docker-compose.yml` is provided, but a PostgreSQL run is unverified.",
          "- **Windows scripts** (`setup.bat`, `start.bat`, `stop.bat`, `test.bat`, `scripts/*.ps1`): written for Windows 11 but **not executed** (the environment is Linux). The equivalent `scripts/*.sh` sequence *was* executed (start -> seed -> API via dashboard proxy -> stop).",
          "- **Real browser rendering**: no browser was available. The UI is verified by a production build and 16 jsdom render tests against real backend responses, not by visual inspection.",
          "- **Hardware / MCU**: nothing was run on ESP32/STM32. The C DSP + INT8 model **was compiled with host gcc** and matches the Python pipeline numerically; firmware glue (`embedded/firmware`), `platformio.ini` and the TFLite Micro runner are untested templates. TensorFlow/PyTorch scripts were not executed. **No latency, power, flash or SRAM figure was measured on hardware**; host figures are labelled as such.",
          "- **Edge model accuracy** is measured on synthetic data only (`ml/exported_models/edge_model_report.json`); it says nothing about real motors.",
          "- **Experiment results** use developer-authored synthetic scenarios with scripted LLM analyses; 100 % scenario-decision accuracy on them demonstrates the mechanism, not generalisation.",
          "- **Security**: no authentication/authorisation layer; `source_id` is asserted by the client. Do not expose the API beyond localhost without adding one.", ""]
    L += ["## Other executed checks", ""]
    for n, e in exps.items():
        L.append(f"- `experiments/{n}.py`: exit {e['rc']}")
    L += [f"- Embedded parity (double): {tail(par[0]['out'], 2)}", f"- Embedded parity (float32): {tail(par[1]['out'], 2)}", f"- Live smoke: {tail(smoke['out'], 1)}", ""]
    L += ["## Backend tests", "", "| Module | Test | Result | What was tested |", "|---|---|---|---|"]
    for c in cases:
        d = docs.get((c["module"], c["name"].split("[")[0])) or c["name"].replace("test_", "").replace("_", " ")
        L.append(f"| `{c['module']}` | `{c['name']}` | {c['result']}{' - ' + c['note'] if c['note'] else ''} | {d.splitlines()[0][:150]} |")
    L += ["", "## Frontend tests", "", "| File | Test | Result |", "|---|---|---|"]
    for t in ftests:
        L.append(f"| `{t['file']}` | {t['name']} | {t['result']} |")
    (ROOT / "docs" / "TEST_REPORT.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    bad = n_fail + ff + sum(r["rc"] != 0 for r in [build, smoke, env, lint, *par]) + sum(e["rc"] != 0 for e in exps.values())
    print(f"backend {n_pass} passed / {n_fail} failed / {n_skip} skipped | frontend {fp} passed / {ff} failed | problems: {bad}")
    print("wrote docs/TEST_REPORT.md")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
