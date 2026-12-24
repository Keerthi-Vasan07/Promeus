import dataclasses

import pytest
from fastapi.testclient import TestClient

from backend.config import get_settings
from backend.database.seed import seed_database
from backend.database.session import Database
from backend.feedback.offline import ScriptedLLM
from backend.knowledge.embeddings import HashingBackend
from backend.main import create_app
from backend.evaluation.scenarios import SCENARIOS, build_script
from backend.services.context import build_context
from backend.services.events import EventHub

_EMBEDDER = HashingBackend()


def make_ctx(tmp_path, llm=None, vcfg=None, name="t.db"):
    st = dataclasses.replace(get_settings(), database_url=f"sqlite:///{(tmp_path / name).as_posix()}", feedback_backend="offline_demo", log_level="WARNING")
    db = Database(st.database_url)
    db.migrate()
    ctx = build_context(st, db=db, llm=llm or ScriptedLLM(build_script()), hub=EventHub(), embedder=_EMBEDDER)
    if vcfg is not None:
        ctx = ctx.derive(vcfg=vcfg)
    seed_database(ctx)
    return ctx


@pytest.fixture
def ctx(tmp_path):
    return make_ctx(tmp_path)


@pytest.fixture
def client(ctx):
    app = create_app(ctx.settings, ctx=ctx)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def S():
    return {s.key: s for s in SCENARIOS}
