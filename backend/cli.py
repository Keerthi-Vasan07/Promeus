"""Maintenance commands:  python -m backend.cli <init-db|seed|train-edge|rebaseline-models|check>"""
from __future__ import annotations

import json
import sys

from backend.config import get_settings


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "check"
    st = get_settings()
    if cmd == "train-edge":
        from ml.training.train_numpy import train_and_export
        print(json.dumps(train_and_export(st.edge_model_path), indent=2))
        return 0
    from backend.database.seed import seed_database
    from backend.services.context import build_context
    ctx = build_context(st)
    if cmd == "init-db":
        print("migrations:", ctx.db.migrate())
        print("seed:", seed_database(ctx))
    elif cmd == "seed":
        print(seed_database(ctx))
    elif cmd == "rebaseline-models":
        from sqlalchemy import delete
        from backend.database.models import ModelRegistry
        from backend.evaluation.integrity import register_models
        ctx.db.migrate()
        with ctx.db.session() as s:
            s.execute(delete(ModelRegistry))
            register_models(s, st)
        print("model registry re-baselined from current artifacts")
    elif cmd == "check":
        ctx.db.ping()
        print("database OK:", st.database_url.split("@")[-1])
        print("ollama:", json.dumps(ctx.llm.health()))
        print("embedding:", ctx.embedder.info())
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
