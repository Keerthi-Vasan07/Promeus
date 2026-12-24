"""Validated feedback adaptation: startup transient correction + shutdown consensus + class matching. Run: python experiments/feedback_adaptation/run_adaptation.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _common import make_ctx, submit  # noqa: E402
from backend.evaluation.regression import evaluate_policy, success_rate  # noqa: E402

ctx = make_ctx()
for k in ("S01", "S06", "S07", "S08", "S12", "S13"):
    submit(ctx, k)
with ctx.db.session() as s:
    pol = ctx.policies.active(s)
    print(f"\nActive policy v{pol.version}: {[r['rule_id'] + ' ' + r['condition'] + '->' + r['behavior'] for r in pol.policy['rules']]}")
print(f"Pool success after adaptation: {success_rate(evaluate_policy(ctx.tasks, ctx.foundation, pol.policy)):.1%} (baseline 75.7%)")
