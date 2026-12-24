# Experiments

Runnable, deterministic scripts that use an isolated in-memory PROMEUS instance with **synthetic scripted** feedback analyses
(no Ollama needed). The full A/B/C/D comparison is `POST /api/evaluation/run` (Evaluation center).

| script | shows |
|---|---|
| `baseline/run_baseline.py` | experiment A: agent without adaptation |
| `feedback_adaptation/run_adaptation.py` | validated adaptation (new classes, confirmations, class matching) |
| `bad_feedback/run_bad_feedback.py` | duplicate, contradictory, unsafe and injection feedback rejected |
| `regression/run_regression.py` | wrong consensus approved by validation, then rolled back (or not, when rollback is disabled) |
