"""Wrong 3-operator consensus passes validation, is caught by regression testing and rolled back. Run: python experiments/regression/run_regression.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _common import make_ctx, submit  # noqa: E402

for rollback in (False, True):
    print(f"\n--- automatic rollback {'ENABLED' if rollback else 'DISABLED'} ---")
    ctx = make_ctx(rollback_enabled=rollback)
    for k in ("S09", "S10", "S11"):
        submit(ctx, k)
    with ctx.db.session() as s:
        print("active policy rules:", [r["rule_id"] + ":" + r["condition"] for r in ctx.policies.active(s).policy["rules"]])
