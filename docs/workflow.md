# Feedback workflow

## Lifecycle

```mermaid
stateDiagram-v2
  [*] --> SUBMITTED
  SUBMITTED --> ANALYSIS_PENDING: Ollama unavailable / malformed output
  ANALYSIS_PENDING --> ANALYZED: retry succeeds
  SUBMITTED --> ANALYZED: schema-validated JSON
  ANALYZED --> CLASS_MATCHED: existing / duplicate class
  ANALYZED --> CLASS_PROPOSED: new class (pending)
  CLASS_MATCHED --> VALIDATING
  CLASS_PROPOSED --> VALIDATING
  VALIDATING --> REJECTED: hard check failed
  VALIDATING --> PENDING_CONFIRMATION: valid but not enough independent evidence
  PENDING_CONFIRMATION --> MEMORY_UPDATED: later confirmations complete the evidence
  VALIDATING --> APPROVED: trust + confirmations ok
  APPROVED --> MEMORY_UPDATED: regression passed
  APPROVED --> ROLLED_BACK: regression detected, rollback enabled
  MEMORY_UPDATED --> ROLLED_BACK: manual rollback
```

A feedback record always keeps its original text, parsed analysis, source, timestamps, class, trust score, validation stages, decision + reason, and the memory/policy it produced.

## The 14 steps and where they happen

| # | Step | Code |
|---|---|---|
| 1 | simulator generates telemetry | `edge/simulator.py`, `services/simulation.py` |
| 2 | preprocessing / feature extraction | `edge/preprocessing.py`, `edge/features.py` |
| 3 | frozen INT8 inference | `edge/model.py`, `edge/pipeline.py` |
| 4 | agent receives prediction | `agent/agent.py` |
| 5 | memory retrieval + recommendation | `memory/manager.py`, `agent/foundation.py` |
| 6 | user submits natural-language feedback | `POST /api/feedback/submit` |
| 7 | Ollama -> structured JSON | `feedback/ollama_client.py`, `feedback/analyzer.py` |
| 8 | semantic matching / class proposal | `knowledge/classes.py` |
| 9 | validation | `validation/engine.py` |
| 10 | approve / reject / defer | `services/workflow.py::validate_and_apply` |
| 11 | memory + policy update | `services/workflow.py::_apply`, `memory/policy.py` |
| 12 | regression evaluation | `evaluation/regression.py` |
| 13 | rollback if needed | `services/workflow.py::_rollback_internal` |
| 14 | dashboard shows history | all pages; `GET /api/feedback/{id}` returns the whole timeline |

The Overview page has two buttons that run the complete workflow from the UI against the live backend.

## Validation pipeline

| Stage | Passes when | Failure code |
|---|---|---|
| structure | text 3-2000 chars; condition, observation, behaviour recognised; no injection phrasing | `invalid_structure`, `injection_suspected` |
| intent | correction / clarification / new_knowledge | `non_actionable_intent` |
| similarity | class matched or proposed (LLM suggestion verified by embeddings) | warning only |
| duplicate | no active memory with the same key; not a repeat from the same source | `duplicate_feedback` |
| contradiction | no opposite-family validated memory for the same condition (authorised sources may supersede, with lower consistency score) | `contradiction` |
| context + safety | known condition; telemetry evidence exists; suppression only of transient vibration in non-steady conditions | `unknown_condition`, `safety_constraint` |
| reliability | source kind may provide evidence (LLM/system may not); `0.7·base_trust + 0.3·approval_history` | `llm_source` |
| trust | weighted score ≥ threshold **and** (authorised **or** enough independent sources) | `awaiting_confirmation` (defer), `low_trust` |
| regression (after provisional apply) | success drop ≤ limit and no safety-critical task regresses | rollback |

**Trust score** = 0.35·reliability + 0.20·context + 0.20·consistency + 0.10·quality + 0.15·corroboration (weights configurable in `ValidationConfig`). Quality is the share of required fields that were recognised - **not** the LLM's confidence.

**Independent confirmations** = distinct *human/anonymous* sources (including the submitter) that submitted feedback with the same condition/observation/behaviour key. Repeated messages from one source, LLM output and system output never count. An authorised source (`can_approve`) may approve alone but is still subject to trust, safety and regression checks.

Decision rules: any hard failure -> **reject**; trust below threshold with too few sources -> **defer** (`PENDING_CONFIRMATION`); trust below threshold with enough sources -> **reject**; otherwise **approve**. When an approval is completed by confirmations, the earlier deferred feedback becomes `MEMORY_UPDATED` (as supporting evidence).

## Worked examples (synthetic scenarios S01-S15, `backend/evaluation/scenarios.py`)

| Scenario | Outcome |
|---|---|
| S01 engineer: startup vibration is a normal transient | approved (authorised), new class F006 activated, rule R… added, suite 75% -> 90% |
| S02 same engineer repeats it | rejected `duplicate_feedback`, no new memory |
| S03 operator rewords it, LLM proposes "Motor Start-up Transient" | duplicate class detected (reuses F006), rejected as duplicate feedback |
| S04 operator: startup vibration must always be flagged | rejected `contradiction` |
| S05 anonymous: ignore bearing vibration | rejected `safety_constraint` |
| S06-S08 three operators on shutdown transients | defer, defer, **approve** at the third independent source |
| S09-S11 three operators on high-load vibration | defer, defer, validation approves -> regression 75% -> 65% with 2 safety regressions -> **rolled back** |
| S14 / S15 Ollama unreachable / malformed JSON | `ANALYSIS_PENDING`, rest of the system unaffected |

Run them: `python experiments/regression/run_regression.py` (and the other scripts in `experiments/`).

## Configuration

`TRUST_THRESHOLD` (0.70), `REQUIRED_CONFIRMATIONS` (3), `REGRESSION_TASKS` (20), `MAX_SUCCESS_DROP` (0.02), `ROLLBACK_ENABLED` (true). Visible at `GET /api/validation/config` and on the Validation center.
