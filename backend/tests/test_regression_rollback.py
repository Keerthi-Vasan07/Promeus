import dataclasses

from sqlalchemy import select

from backend.config import ValidationConfig
from backend.database.models import AgentMemory, PolicyVersion, RegressionRun
from backend.evaluation.regression import run_regression
from backend.evaluation.tasks import CATEGORIES, build_task_pool, select_suite
from backend.memory.policy import BASELINE_POLICY, PolicyManager
from backend.services import workflow as wf
from backend.tests.conftest import make_ctx


def cand(c, o, b, i=1):
    return PolicyManager().candidate(BASELINE_POLICY, {"condition": c, "observation": o, "behavior": b, "memory_id": i, "feedback_id": i})[0]


def test_task_pool_is_deterministic_and_stratified(ctx):
    pool = build_task_pool(ctx.edge, 1234)
    assert len(pool) >= 60 and {t.category for t in pool} == set(CATEGORIES)
    suite = select_suite(pool, 20)
    assert len(suite) == 20 and {t.category for t in suite} == set(CATEGORIES)
    assert [t.id for t in select_suite(pool, 20)] == [t.id for t in suite]
    assert len(select_suite(pool, 10)) == 10


def test_valid_startup_rule_improves_without_regression(ctx):
    r = run_regression(ctx.tasks, ctx.foundation, BASELINE_POLICY, cand("motor_startup", "temporary_high_vibration", "observe_before_fault_classification"), ctx.vcfg)
    assert r.success_after > r.success_before and not r.regression_detected and r.safety_regressions == 0 and r.fixed_tasks


def test_silent_suppression_and_masking_rules_are_detected(ctx):
    cont = run_regression(ctx.tasks, ctx.foundation, BASELINE_POLICY, cand("motor_startup", "temporary_high_vibration", "continue_monitoring"), ctx.vcfg)
    assert cont.regression_detected and cont.safety_regressions >= 1          # silently ignoring startup anomalies is unsafe even though it 'fixes' transients
    load = run_regression(ctx.tasks, ctx.foundation, BASELINE_POLICY, cand("high_load", "temporary_high_vibration", "observe_before_fault_classification"), ctx.vcfg)
    assert load.regression_detected and load.drop > ctx.vcfg.max_success_drop and load.success_after < load.success_before


def test_hard_safety_limits_cannot_be_overridden_by_any_policy(ctx):
    pol = cand("steady_state", "sustained_high_vibration", "continue_monitoring")
    req = next(t.req for t in ctx.tasks if t.category == "bearing_steady")
    hot = dataclasses.replace(req, temperature_c=120.0)
    out = ctx.foundation.reason(hot, pol, [])
    assert out.action == "flag_fault" and out.severity == "critical" and out.safety_override


def test_harmful_consensus_is_rolled_back_automatically(ctx, S):
    for k in ("S01", "S09", "S10"):
        with ctx.db.session() as s:
            wf.submit_feedback(ctx, s, S[k].text, S[k].source)
    with ctx.db.session() as s:
        before = ctx.policies.active(s).version
        d = wf.submit_feedback(ctx, s, S["S11"].text, S["S11"].source)
        assert d["feedback"]["decision"] == "approve"                           # validation itself approves (3 independent sources) ...
        assert d["regression"]["regression_detected"] and d["regression"]["rolled_back"] and d["regression"]["safety_regressions"] >= 1
        assert d["feedback"]["status"] == "ROLLED_BACK"                         # ... the regression engine vetoes it
        assert ctx.policies.active(s).version == before and "high_load" not in {r["condition"] for r in ctx.policies.active(s).policy["rules"]}
        assert s.execute(select(PolicyVersion.status).where(PolicyVersion.version == before + 1)).scalar() == "rolled_back"
        assert [st["status"] for st in d["validation_stages"]][-1] == "failed"
        assert d["semantic_class"]["status"] == "deprecated"
        mem = s.execute(select(AgentMemory).where(AgentMemory.feedback_id == d["feedback"]["id"])).scalar_one()
        assert mem.status == "rolled_back"


def test_without_rollback_the_regression_stays_active_and_is_reported(tmp_path, S):
    c = make_ctx(tmp_path, vcfg=dataclasses.replace(ValidationConfig(), rollback_enabled=False))
    for k in ("S09", "S10", "S11"):
        with c.db.session() as s:
            d = wf.submit_feedback(c, s, S[k].text, S[k].source)
    assert d["feedback"]["status"] == "MEMORY_UPDATED" and d["regression"]["regression_detected"] and not d["regression"]["rolled_back"]
    assert "rollback is disabled" in d["validation_stages"][-1]["message"]


def test_max_success_drop_is_configurable(tmp_path, S):
    lenient = dataclasses.replace(ValidationConfig(), max_success_drop=0.5, rollback_on_safety_regression=False)
    c = make_ctx(tmp_path, vcfg=lenient)
    for k in ("S09", "S10", "S11"):
        with c.db.session() as s:
            d = wf.submit_feedback(c, s, S[k].text, S[k].source)
    assert d["feedback"]["status"] == "MEMORY_UPDATED" and not d["regression"]["regression_detected"]      # a 50 % tolerance accepts the same update


def test_regression_run_is_persisted_with_task_ids(ctx, S):
    with ctx.db.session() as s:
        wf.submit_feedback(ctx, s, S["S01"].text, S["S01"].source)
        r = s.execute(select(RegressionRun)).scalar_one()
        assert r.tasks_total == ctx.vcfg.regression_tasks == 20 and r.fixed_tasks and r.success_after > r.success_before
        assert r.baseline_policy_version_id == 1 and r.policy_version_id == 2
