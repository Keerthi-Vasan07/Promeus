import pytest
from sqlalchemy import select

from backend.database.models import AgentMemory, PolicyVersion, SemanticClass
from backend.services import workflow as wf


def run(ctx, S, key):
    with ctx.db.session() as s:
        return wf.submit_feedback(ctx, s, S[key].text, S[key].source)


def versions(ctx):
    with ctx.db.session() as s:
        return [(v.version, v.status, v.parent_id) for v in s.execute(select(PolicyVersion).order_by(PolicyVersion.version)).scalars()]


def test_baseline_policy_and_versioning_chain(ctx, S):
    assert versions(ctx) == [(1, "active", None)]
    run(ctx, S, "S01")
    run(ctx, S, "S12")
    assert versions(ctx) == [(1, "superseded", None), (2, "superseded", 1), (3, "active", 2)]
    with ctx.db.session() as s:
        pol = ctx.policies.active(s)
        assert {r["condition"] for r in pol.policy["rules"]} == {"motor_startup", "steady_state"}
        assert pol.change_summary.startswith("rule R") and pol.feedback_id and "validated feedback" in " ".join(pol.policy["rule_instructions"].values())
        v2 = s.execute(select(PolicyVersion).where(PolicyVersion.version == 2)).scalar_one()
        assert len(v2.policy["rules"]) == 1                      # previous state preserved as an immutable snapshot


def test_manual_rollback_restores_previous_state_everywhere(ctx, S):
    d = run(ctx, S, "S01")
    cls_id = d["semantic_class"]["id"]
    with ctx.db.session() as s:
        res = wf.rollback_policy(ctx, s, None, "maintenance_engineer", "operator doubts it")
        assert res["rolled_back_version"] == 2 and res["active_version"] == 1
    assert versions(ctx) == [(1, "active", None), (2, "rolled_back", 1)]
    with ctx.db.session() as s:
        assert ctx.policies.active(s).policy["rules"] == []
        assert s.execute(select(AgentMemory.status).where(AgentMemory.memory_type == "validated_observation")).scalar() == "rolled_back"
        assert s.get(SemanticClass, cls_id).status == "deprecated"
        det = wf.feedback_detail(ctx, s, d["feedback"]["id"])
        assert det["feedback"]["status"] == "ROLLED_BACK" and det["feedback"]["rolled_back"] is True
        pv = s.execute(select(PolicyVersion).where(PolicyVersion.version == 2)).scalar_one()
        assert "manual rollback" in pv.rollback_reason and pv.rolled_back_at is not None


def test_baseline_cannot_be_rolled_back_and_missing_version_is_404(ctx):
    with ctx.db.session() as s:
        with pytest.raises(ValueError):
            wf.rollback_policy(ctx, s, None, "x", "x")
        with pytest.raises(LookupError):
            wf.rollback_policy(ctx, s, 999, "x", "x")


def test_new_version_after_rollback_branches_from_restored_version(ctx, S):
    run(ctx, S, "S01")
    with ctx.db.session() as s:
        wf.rollback_policy(ctx, s, None, "maintenance_engineer", "test")
    run(ctx, S, "S12")
    assert versions(ctx) == [(1, "superseded", None), (2, "rolled_back", 1), (3, "active", 1)]


def test_manual_structured_update_goes_through_validation(ctx):
    with ctx.db.session() as s:
        d = wf.process_structured_update(ctx, s, "motor_startup", "temporary_high_vibration", "observe_before_fault_classification", "operator note", "operator_1")
        assert d["feedback"]["status"] == "PENDING_CONFIRMATION"                # no back door for unauthorised sources
        d = wf.process_structured_update(ctx, s, "motor_startup", "temporary_high_vibration", "observe_before_fault_classification", "engineer note", "maintenance_engineer")
        assert d["feedback"]["status"] == "MEMORY_UPDATED" and d["analysis"]["backend"] == "manual_structured"
        with pytest.raises(ValueError):
            wf.process_structured_update(ctx, s, "motor_startup", "bogus", "flag_fault", "x", "maintenance_engineer")


def test_agent_uses_approved_memory_and_policy_and_records_reasoning(ctx, S):
    from backend.edge.simulator import MotorSimulator
    from backend.services.ingest import ingest_window
    sim = MotorSimulator(21)
    def startup_decision():
        with ctx.db.session() as s:
            ev = ingest_window(ctx, s, sim.window("startup", progress=0.4), "t")
            while ev.edge_label != "anomaly":
                ev = ingest_window(ctx, s, sim.window("startup", progress=0.4), "t")
            return ctx.agent.decide(s, ev)
    before = startup_decision()
    assert before["action"] == "flag_fault" and not before["applied_rule_ids"] and before["retrieved_memories"] == []
    run(ctx, S, "S01")
    after = startup_decision()
    assert after["action"] == "observe_before_fault_classification" and after["applied_rule_ids"] and after["retrieved_memories"]
    assert "Validated rule" in after["explanation"] and "rpm_trend_check" in after["tools"] and after["policy_version"] == 2
    assert after["tool_results"]["rpm_trend_check"]["state"] == "accelerating"
    with ctx.db.session() as s:
        ev = ingest_window(ctx, s, sim.window("steady", "bearing"), "t")
        assert ctx.agent.decide(s, ev)["action"] in ("flag_fault", "escalate_to_operator")      # real faults are still flagged


def test_observation_window_expires_into_fault(ctx, S):
    """'observe before classification' is bounded: persistent anomalies escalate after N windows."""
    from backend.edge.simulator import MotorSimulator
    from backend.services.ingest import ingest_window
    run(ctx, S, "S01")
    sim, actions = MotorSimulator(3), []
    with ctx.db.session() as s:
        for _ in range(9):
            ev = ingest_window(ctx, s, sim.window("startup", progress=0.3), "t")
            if ev.edge_label == "anomaly":
                actions.append(ctx.agent.decide(s, ev)["action"])
    assert actions[0] == "observe_before_fault_classification" and actions[-1] == "flag_fault"


def test_short_term_memory_and_consolidation(ctx):
    from backend.edge.simulator import MotorSimulator
    from backend.services.ingest import ingest_window
    sim = MotorSimulator(8)
    with ctx.db.session() as s:
        for _ in range(6):
            ctx.agent.decide(s, ingest_window(ctx, s, sim.window("steady"), "t"))
        snap = ctx.memory.snapshot(s)
        assert len(snap["short_term"]) > 0 and snap["counts"]["validated_active"] == 0
        res = ctx.memory.consolidate(s)
        assert res["long_term_created"] >= 1 and ctx.memory.snapshot(s)["long_term"]
