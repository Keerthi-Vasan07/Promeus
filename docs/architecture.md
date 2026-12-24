# Architecture

PROMEUS is a **modular monolith**: one FastAPI process, one relational database, one React dashboard. No microservices, no message broker.

```mermaid
flowchart LR
  subgraph Edge["Edge layer (simulated; MCU-ready interface)"]
    SIM[Motor simulator<br/>128-sample windows] --> PRE[Preprocess<br/>detrend + band-pass]
    PRE --> FEAT[12 features] --> M8[Frozen INT8 MLP<br/>normal / anomaly]
    DEV[ESP32 / STM32<br/>JSON frames] -.->|POST /api/sensors/telemetry| PRE
  end
  M8 --> AG
  subgraph Core["Backend (FastAPI)"]
    AG[AI agent<br/>frozen foundation reasoner + tools] <--> MEM[(Adaptive memory<br/>+ versioned policy)]
    FB[Feedback intelligence<br/>Ollama -> schema-validated JSON] --> SEM[Semantic classes<br/>embeddings + FAISS]
    SEM --> VAL[Validation engine<br/>structure . intent . duplicate . contradiction .<br/>context+safety . reliability . trust . confirmations]
    VAL -->|approve| UPD[Provisional update<br/>new policy version]
    UPD --> REG[Regression engine<br/>20 stratified tasks]
    REG -->|drop > 2 pp or safety regression| RB[Automatic rollback]
    REG -->|ok| MEM
    RB --> MEM
    EXP[Experiments A-D<br/>isolated DBs] --> REG
  end
  DB[(SQLite / PostgreSQL)] --- Core
  Core <-->|REST + WebSocket| UI[React dashboard<br/>8 pages]
  OLL[Ollama<br/>qwen3:4b / deepseek-r1:7b] --> FB
```

## Code map

| Area | Path | Responsibility |
|---|---|---|
| Edge | `backend/edge/` | simulator, preprocessing (causal SOS band-pass), feature extraction, INT8 model (host reference), pipeline, operating-condition inference |
| Agent | `backend/agent/` | `FoundationModel` adapter (rules default, optional Ollama narration), tools, agent loop |
| Feedback | `backend/feedback/` | Ollama client (JSON-schema output, retries, back-off, malformed handling), analyzer, offline/scripted analysis clients |
| Knowledge | `backend/knowledge/` | embedding backends (sentence-transformers / lexical hashing), FAISS index, class manager (match, propose, duplicates, merge, history) |
| Validation | `backend/validation/` | the safe-validation pipeline and decision logic |
| Memory | `backend/memory/` | adaptive memory, versioned policy, rollback |
| Evaluation | `backend/evaluation/` | task pool, regression engine, scenarios, experiments, SHA-256 integrity |
| Services | `backend/services/` | workflow orchestration, ingestion, simulation runner, event hub, audit chain, app context |
| API | `backend/api/`, `backend/main.py` | REST + WebSocket |
| Database | `backend/database/` | models, Alembic migrations, seed data |
| Frontend | `frontend/src/` | pages, charts, shared UI, API client, live WebSocket context |
| TinyML / firmware | `ml/`, `embedded/` | training/quantisation scripts, C reference (verified against Python on a host compiler), firmware glue |

## Five separate entities

The prompt requires these to stay distinct; they are separate tables and code paths:

1. **Edge-model classes** - only `normal` / `anomaly`, produced by the frozen INT8 model. Never rewritten by feedback.
2. **Semantic knowledge classes** - concepts such as "Startup Transient Vibration" (`semantic_classes`). Extracted from feedback, always created as *pending*.
3. **Feedback records** - the original sentence, source, parsed analysis, trust and decision (`feedback_records`, `feedback_analysis`).
4. **Memory records** - validated observations, short/long-term entries (`agent_memories`).
5. **Agent policies** - immutable, versioned snapshots of rules, instructions, tool preferences and workflow steps (`policy_versions`).

## What adaptation can and cannot change

| Changes | Never changes |
|---|---|
| memory records | foundation-model parameters (hashed artifact, verified before/after every experiment) |
| agent instructions, tool-selection preferences, workflow steps | frozen edge-model weights and output labels |
| validated semantic knowledge (classes) | hard safety limits (RMS 2.5 g, 90 °C) |

A policy *rule* can change the agent's **action** for an edge anomaly in a named operating condition (e.g. `motor_startup`: observe before classifying). It cannot change the edge label: the dashboard keeps showing `anomaly` for a startup transient, and the agent explains why it is waiting.

## Key design decisions

* **LLM output is untrusted data.** The feedback LLM only fills a flat, enum-constrained JSON schema (validated with Pydantic, repaired once, then marked *analysis pending*). Its self-reported confidence is stored and displayed but has weight 0 everywhere. Its class suggestions are verified with embeddings (an unsupported suggestion is ignored). Its output never counts as an independent confirmation.
* **Embedding backends are swappable.** `sentence-transformers` (all-MiniLM-L6-v2) when installed; otherwise a lexical feature-hashing fallback that works offline. The active backend and thresholds are shown in the UI; the lexical fallback captures wording overlap, not deep semantics (domain anchor terms such as *startup* vs *shutdown* are up-weighted so they do not collapse into duplicates).
* **Safety constraints are code, not prompts.** Only `temporary_high_vibration` in `motor_startup`, `motor_shutdown`, or `high_load` may ever be suppressed. Steady-state suppression, suppression of sustained vibration or temperature, contradictions with validated memory (unless an authorised source supersedes), and injection-like phrasing are rejected before any update.
* **"Observe before classification" is a bounded delay.** After N persistent anomalous windows (default 5) the agent escalates to a fault. Silently ignoring an anomaly (`continue_monitoring`) at startup is treated as a safety regression by the task suite.
* **Regression is the last line of defence.** A provisional update is applied as a new policy version, tested against a deterministic stratified suite (default 20 tasks across 12 categories) and rolled back automatically if success drops by more than the configured limit (default 2 percentage points) **or** any safety-critical task that passed before now fails. A net improvement does not hide a safety regression.
* **Rollback is a state transition, not a deletion.** The rolled-back version stays in history (status `rolled_back`, reason, timestamp); its memories become `rolled_back`; memories it superseded are restored; classes it activated become `deprecated`; the parent version becomes active again.
* **Everything is traceable.** Each feedback has a hash-chained audit trail (`audit_logs.feedback_id`), validation stage rows, a trust-score row, a regression row and links to the memory and policy version it produced.
* **Experiments never touch live data.** Each configuration runs in its own in-memory database with a scripted LLM (or live Ollama on request) and a `NullHub`.

## Known limitations

See the README ("What is and is not verified") and `docs/TEST_REPORT.md`.
