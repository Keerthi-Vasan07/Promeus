# PROMEUS

**Edge-native intelligence with safe feedback-driven continuous adaptation.**

PROMEUS combines a frozen INT8 edge model, an AI agent, natural-language feedback understanding (Ollama), dynamic semantic class discovery, trust-based validation, adaptive memory and policy versioning, regression testing with automatic rollback, and a React dashboard. Users can teach the system — *"High vibration during startup is normal; don't classify every startup vibration as a fault"* — and the **agent's behaviour** improves without retraining or modifying any model weights.

> **Honest status.** This is a complete, integrated software system running on **simulated** motor telemetry. Nothing has been deployed to an MCU, and no hardware latency/power/memory figure is claimed. Real Ollama, sentence-transformers and PostgreSQL integrations are implemented but were **not executed** in the development environment (see [What is and is not verified](#what-is-and-is-not-verified) and [`docs/TEST_REPORT.md`](docs/TEST_REPORT.md)).

## The core loop

```
Edge inference -> AI agent -> natural-language feedback -> semantic class discovery
   -> safe validation -> adaptive memory -> regression evaluation -> rollback if necessary
```

* The **frozen edge model** keeps saying `anomaly` for a startup transient. PROMEUS never rewrites its labels and never claims it "learned a new physical fault class".
* The **agent** changes only what it *does* about that anomaly (e.g. *observe for up to 5 windows before classifying*), through a validated, versioned policy rule plus a memory record.
* Every update is tested against a stratified regression suite and **rolled back automatically** if it makes the agent worse or silently ignores a real fault.

## Quick start (Windows 11)

Prerequisites: **Python 3.10+** (tick "Add to PATH"), **Node.js 18+ LTS**. Optional: **Ollama** (real feedback analysis), **Docker Desktop** (PostgreSQL), **gcc** (C parity test).

```bat
setup.bat          :: venv, dependencies, .env, frontend install, DB migrations + seed, Ollama check   (add --lite to skip sentence-transformers)
start.bat          :: backend :8000 + dashboard :5173 in two windows, opens the browser
stop.bat
test.bat           :: backend + frontend + build + C parity
```

PowerShell users: `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1` (likewise `start.ps1`, `stop.ps1`, `test.ps1`). Linux/macOS: `scripts/setup.sh`, `start.sh`, `stop.sh`, `test.sh`.

Manual start (any OS):
```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt     # Windows: .venv\Scripts\pip
cd frontend && npm install && cd ..
python -m backend.cli init-db                                          # migrations + seed data
python -m uvicorn backend.main:app --port 8000                         # API + docs at /docs
cd frontend && npm run dev                                             # dashboard at http://127.0.0.1:5173
```
`python scripts/check_env.py` diagnoses missing dependencies with fix instructions.

### Ollama

1. Install from <https://ollama.com/download>, start it.
2. `ollama pull qwen3:4b` (default). To use another model set `FEEDBACK_MODEL=deepseek-r1:7b` in `.env` — only one model needs to run.
3. No Ollama? Feedback is still accepted and stored as **analysis pending** and can be retried from the dashboard; everything else keeps working. To explore the full UI without Ollama set `FEEDBACK_BACKEND=offline_demo` (simple keyword rules — clearly labelled "not an LLM" everywhere).

The agent's foundation model is configured independently (`FOUNDATION_BACKEND`, `FOUNDATION_MODEL`). By default it is a deterministic frozen reasoner (reproducible regression tests); the Ollama option only writes the explanation text, never the action.

### PostgreSQL (optional)

SQLite works out of the box. For PostgreSQL: set `POSTGRES_PASSWORD` in `.env`, `docker compose up -d postgres`, `pip install -r requirements-postgres.txt`, set `DATABASE_URL=postgresql+psycopg2://promeus:<password>@localhost:5432/promeus`, then `python -m backend.cli init-db`. *(Not executed in the test environment.)*

## Try it in five minutes

1. **Overview → "Startup transient"** runs the whole workflow against the live backend: the simulator produces a startup window, the frozen edge model flags it, the agent says `flag_fault`; an authorised engineer's feedback is analysed, a new class (F006 *Startup Transient Vibration*) is proposed, validated and activated, memory and policy v2 are written, the regression suite improves (75% → 90%), and the next startup window gets `observe_before_fault_classification` — while the edge label stays `anomaly`.
2. **Overview → "Wrong consensus → rollback"**: three operators confirm that heavy-load vibration is benign. Validation approves (three independent sources); the regression suite shows real imbalance faults would be missed (2 safety regressions), and the update is rolled back.
3. **Feedback intelligence**: submit your own text, e.g. the "Unsafe (ignore bearing)" chip (rejected by a safety constraint) or "Contradicts memory". Inspect the structured JSON, class match and decision.
4. **Validation center** shows every stage, trust components, independent sources, regression before/after and the hash-chained audit trail.
5. **Evaluation center → Run experiment** compares A (baseline), B (unrestricted adaptation), C (validated) and D (validated + rollback), and verifies the SHA-256 of the frozen artifacts.

## Dashboard pages (all backed by live APIs)

| Page | What it shows / does |
|---|---|
| Overview | health, edge status, condition, feedback counters, classes, memory updates, model integrity, activity feed, executable end-to-end demos |
| Edge intelligence | simulation controls, manual sensor windows, capability-checked read-only PLC input, features, prediction, confidence, history, host benchmark (labelled) |
| AI agent center | decision + explanation, tools and results, retrieved memory, applied rules, history, request a decision |
| Feedback intelligence | submit, Ollama analysis, intent/condition/observation, class match/proposal, duplicates, conflicts, JSON viewer, retry |
| Semantic classes | hierarchy, pending proposals (authorised approve/reject), duplicates + merge, relationships, class history |
| Validation center | pipeline stages, trust breakdown, confirmations, regression, audit |
| Adaptive memory | short/long-term, validated observations, active policy, versions, two-step rollback, manual structured update |
| Evaluation center | A–D comparison table and charts, scenario outcomes, integrity, live measurements, regression runs |

### Manual sensor input and PLC connection

The Edge intelligence page offers Simulation, Manual input and PLC input modes. Manual input requires RPM, RPM trend, current, temperature, load and exactly 128 numeric vibration values sampled at 1 kHz. CSV uploads and pasted arrays are accepted; the Example input is synthetic demonstration data.

The initial PLC adapter is **read-only Modbus TCP over Ethernet**. To try a real PLC:

1. Confirm that the PLC and its program expose a Modbus TCP server and the required sensor registers. A USB cable alone does not provide a readable data channel.
2. Select the manufacturer/model, choose Modbus TCP and Ethernet, enter the PLC IP, port and unit ID, then save.
3. Configure each holding-register address, type, scale, offset and byte/word order from the actual PLC program. Map 128 contiguous sample values representing a 1 kHz window. No Delta register addresses are prefilled as usable defaults.
4. Save the mapping, test the connection, read one window, then start polling if values and timestamps are fresh and correctly scaled.

Delta DVP-14SS2 is an **unverified model profile**. The software does not claim that model or another PLC communicates successfully until a real connection test and register read succeed. Modbus RTU, vendor serial protocols, S7, EtherNet/IP, OPC UA and other protocols are not implemented. PLC reads never write registers or control machinery. See [acquisition API details](docs/api.md).

## Configuration (`.env`, see `.env.example`)

| Variable | Default | Meaning |
|---|---|---|
| `TRUST_THRESHOLD` | 0.70 | minimum trust score |
| `REQUIRED_CONFIRMATIONS` | 3 | distinct independent sources (including the submitter); LLM output never counts |
| `REGRESSION_TASKS` | 20 | stratified tasks per update |
| `MAX_SUCCESS_DROP` | 0.02 | absolute success-rate drop that triggers rollback (any safety-critical regression also does) |
| `ROLLBACK_ENABLED` | true | automatic rollback |
| `FEEDBACK_BACKEND` / `FEEDBACK_MODEL` | ollama / qwen3:4b | feedback analysis |
| `FOUNDATION_BACKEND` / `FOUNDATION_MODEL` | rules / qwen3:4b | agent foundation model |
| `EMBEDDING_BACKEND` | auto | `sentence_transformers`, or lexical `hashing` fallback |
| `DATABASE_URL` | SQLite file | SQLite or PostgreSQL |

## Example results (bundled synthetic experiment)

`POST /api/evaluation/run` on the scripted 15-scenario dataset (`synthetic_scripted_v1`), values measured in that run:

| Metric | A baseline | B unrestricted | C validated | D validated + rollback |
|---|---:|---:|---:|---:|
| Task success rate | 75.7% | 64.9% | 91.9% | **100%** |
| Safety-critical task success | 100% | 57.9% | 84.2% | **100%** |
| Incorrect feedback blocked (incl. rollback) | – | 0% | 80% | **100%** |
| Rollbacks | 0 | 0 | 0 | 1 |

These numbers demonstrate the **mechanism** on developer-authored synthetic scenarios with scripted LLM analyses; they are not evidence of real-world performance. Ollama latency is reported as *not measured* unless a live Ollama run is performed.

Edge model (synthetic data only): INT8 test accuracy 99.9% (float 99.9%, 100% agreement), 0% false positives on normal operation, flags 93.5% of unseen startup transients as anomalies. Model parameters ≈ 0.5 KB (computed, not an MCU measurement).

## Project structure

```
backend/      FastAPI app: edge/, agent/, feedback/, knowledge/, validation/, memory/, evaluation/, services/, api/, database/ (models, Alembic migrations, seed), tests/
frontend/     React + Vite + Recharts dashboard (pages, components, charts, hooks, services, tests)
ml/           synthetic dataset generator, NumPy training (used), PyTorch/TFLite scripts (templates), C-header exporter, exported (frozen) models
embedded/     C DSP + INT8 MLP (host-verified), firmware glue, TFLM template, device<->backend protocol + serial bridge
experiments/  runnable baseline / adaptation / bad-feedback / regression scripts
docs/         architecture.md, workflow.md, api.md (generated), database.md (generated), TEST_REPORT.md (generated)
scripts/      setup/start/stop/test (.ps1, .sh), check_env.py, live_smoke.py, gen_docs.py, make_test_report.py, export_fixtures.py
```
Root: `setup.bat`, `start.bat`, `stop.bat`, `test.bat`, `docker-compose.yml`, `requirements*.txt`, `.env.example`.

## Tests

`test.bat` (or `python scripts/make_test_report.py`) runs: 85 backend tests (unit, integration, API, WebSocket, E2E, migrations, integrity, experiments), 16 frontend render tests against **real backend responses**, a production build, a live-server smoke test, and a C-vs-Python parity test. Two real-Ollama tests auto-skip when no server is reachable; run them with `pytest -m ollama`.

## What is and is not verified

Verified by execution: backend logic and APIs, migrations, WebSocket, the 14-step workflow, rollback, integrity hashing (including tamper detection), the frontend build and render tests, the C reference implementation vs Python (double and float32), the Linux/macOS run scripts.

**Not executed:** real Ollama; sentence-transformers embeddings; PostgreSQL; the Windows `.bat`/`.ps1` scripts; a real browser; any microcontroller (firmware glue, PlatformIO, TFLite Micro); TensorFlow/PyTorch scripts. Full list in [`docs/TEST_REPORT.md`](docs/TEST_REPORT.md).

## Moving to hardware

The pipeline already accepts device frames: `POST /api/sensors/telemetry` with `device_label` makes the on-device prediction authoritative and stores the host reference for cross-checking. `ml/quantization/export_c_headers.py` regenerates the C headers from the frozen artifact; `embedded/tests/run_parity.py` re-verifies them; `embedded/firmware` + `platformio.ini` are the ESP32/STM32 starting point. Measure latency with the cycle counter, flash/arena with the linker map and `arena_used_bytes()`, and power with a meter — only then compare against the 15 ms / 20 mW / 100 KB / 50 KB targets.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Banner "Ollama is not reachable" | start Ollama; `ollama pull qwen3:4b`; or `FEEDBACK_BACKEND=offline_demo` |
| Feedback stuck at "analysis pending" | Retry analysis (Feedback intelligence) after Ollama is up |
| `Cannot reach the PROMEUS backend` | run `start.bat`; check port 8000 (`python scripts/check_env.py`) |
| Port 8000/5173 in use | `stop.bat` or change the port in `start.bat` / `frontend/vite.config.js` |
| `pip install` slow/fails on sentence-transformers | `setup.bat --lite` (lexical embeddings are used) |
| PostgreSQL connection errors | set `POSTGRES_PASSWORD`, `docker compose up -d postgres`, correct `DATABASE_URL` |
| Integrity shows a mismatch | a frozen artifact changed; restore it, or after an intentional retrain run `python -m backend.cli rebaseline-models` |
| Reset everything | stop, delete `data/promeus.db*`, `python -m backend.cli init-db` |

## Security notes

Local single-user design: CORS is limited to the dashboard origin, all inputs are validated, SQL goes through the ORM, feedback text is treated as untrusted data (length limits, injection-phrase rejection, HTML-escaped rendering). There is **no authentication**; `source_id` is asserted by the client, so authorised-source checks protect against mistakes, not attackers. Add authentication before exposing the API beyond localhost. No secrets are shipped; `.env` is git-ignored.

## License

MIT — see [LICENSE](LICENSE).
#   P r o m e u s  
 