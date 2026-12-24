"""Shared helper: an isolated in-memory PROMEUS instance with SYNTHETIC scripted feedback analyses."""
import dataclasses
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.config import get_settings  # noqa: E402
from backend.database.seed import seed_database  # noqa: E402
from backend.database.session import Database  # noqa: E402
from backend.evaluation.scenarios import SCENARIOS, build_script  # noqa: E402
from backend.feedback.offline import ScriptedLLM  # noqa: E402
from backend.services import workflow as wf  # noqa: E402
from backend.services.context import build_context  # noqa: E402
from backend.services.events import NullHub  # noqa: E402

BY_KEY = {s.key: s for s in SCENARIOS}


def make_ctx(**vcfg_overrides):
    st = dataclasses.replace(get_settings(), database_url="sqlite://", log_level="ERROR")
    db = Database("sqlite://", in_memory=True)
    db.migrate(use_alembic=False)
    ctx = build_context(st, db=db, llm=ScriptedLLM(build_script()), hub=NullHub())
    if vcfg_overrides:
        ctx = ctx.derive(vcfg=dataclasses.replace(ctx.vcfg, **vcfg_overrides))
    seed_database(ctx)
    return ctx


def submit(ctx, key):
    s = BY_KEY[key]
    with ctx.db.session() as sess:
        d = wf.submit_feedback(ctx, sess, s.text, s.source)
    f, reg = d["feedback"], d["regression"]
    line = f"{key} {s.source:<20} -> {f['status']:<22} {f['decision_code'] or '':<22}"
    if reg:
        line += f" suite {reg['success_before']:.0%}->{reg['success_after']:.0%}" + (" ROLLED BACK" if reg["rolled_back"] else "")
    print(line)
    return d
