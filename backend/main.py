"""PROMEUS FastAPI application.  Run:  python -m uvicorn backend.main:app --port 8000"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api.routes import router, ws_router
from backend.config import Settings, get_settings
from backend.database.seed import seed_database
from backend.services.context import AppContext, build_context


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"), "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out)


def configure_logging(level: str) -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(level.upper())
    for noisy in ("alembic", "httpx", "httpcore", "sentence_transformers", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def create_app(settings: Settings | None = None, ctx: AppContext | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    log = logging.getLogger("promeus")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        c = ctx or build_context(settings)
        mode = c.db.migrate()
        seeded = seed_database(c)
        log.info("database ready (%s migrations) seed=%s", mode, seeded)
        c.hub.bind_loop(asyncio.get_running_loop())
        app.state.ctx = c
        health = c.llm.health()
        log.info("feedback LLM backend=%s available=%s model_present=%s", c.llm.backend, health.get("available"), health.get("model_present"))
        yield
        plc_task = c.extras.pop("plc_task", None)
        if plc_task is not None:
            plc_task.cancel()
            try:
                await plc_task
            except asyncio.CancelledError:
                pass
        if c.sim is not None:
            await c.sim.stop()

    app = FastAPI(title="PROMEUS API", version="1.0.0", lifespan=lifespan,
                  description="Edge-native intelligence with safe feedback-driven continuous adaptation.")
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["*"], allow_headers=["*"])
    app.include_router(router)
    app.include_router(ws_router)

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        t0 = time.perf_counter()
        response = await call_next(request)
        if request.url.path.startswith("/api") and request.url.path != "/api/health":
            log.info("%s %s -> %s (%.1f ms)", request.method, request.url.path, response.status_code, (time.perf_counter() - t0) * 1000)
        return response

    @app.exception_handler(LookupError)
    async def _404(_: Request, exc: LookupError):
        return JSONResponse(status_code=404, content={"detail": str(exc.args[0]) if exc.args else "not found"})

    @app.exception_handler(PermissionError)
    async def _403(_: Request, exc: PermissionError):
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(ValueError)
    async def _400(_: Request, exc: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    return app


app = create_app()
