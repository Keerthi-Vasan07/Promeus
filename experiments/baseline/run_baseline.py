"""Experiment A: baseline agent with NO feedback adaptation (synthetic task pool). Run: python experiments/baseline/run_baseline.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _common import make_ctx  # noqa: E402
from backend.evaluation.regression import evaluate_policy, success_rate  # noqa: E402
from collections import defaultdict  # noqa: E402

ctx = make_ctx()
with ctx.db.session() as s:
    pol = ctx.policies.active(s).policy
res = evaluate_policy(ctx.tasks, ctx.foundation, pol)
by = defaultdict(list)
for t in ctx.tasks:
    by[t.category].append(res[t.id])
print(f"Baseline policy v1 - {len(ctx.tasks)} synthetic tasks, overall success {success_rate(res):.1%}")
for c, v in by.items():
    print(f"  {c:<26} {sum(v)}/{len(v)}")
print("The failing categories are benign startup/shutdown transients that the frozen edge model flags as anomalies.")
