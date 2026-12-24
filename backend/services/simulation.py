"""Background SIMULATION of motor telemetry (clearly not real sensor acquisition)."""
from __future__ import annotations

import asyncio
import logging
import time

from backend.edge.simulator import FAULTS, MotorSimulator
from backend.services.context import AppContext
from backend.services.ingest import event_dict, ingest_window, prune

log = logging.getLogger("promeus.sim")

SCENARIOS = {
    "motor_cycle": [("startup", 8), ("steady", 12), ("high_load", 5), ("shutdown", 6)],
    "startup_loop": [("startup", 8), ("steady", 4)],
    "steady": [("steady", 1)],
    "high_load": [("high_load", 1)],
}


class SimulationRunner:
    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.sim = MotorSimulator()
        self.scenario, self.fault, self.interval = "motor_cycle", None, ctx.settings.sim_interval_s
        self.running, self.ticks, self._pos = False, 0, 0
        self._task: asyncio.Task | None = None
        self.started_at: float | None = None
        self.last_error: str | None = None

    def status(self) -> dict:
        return {"running": self.running, "scenario": self.scenario, "fault": self.fault, "interval_s": self.interval, "ticks": self.ticks,
                "available_scenarios": list(SCENARIOS), "available_faults": list(FAULTS), "is_simulation": True,
                "notice": "SIMULATION: synthetic telemetry, not real sensor acquisition.", "last_error": self.last_error}

    def configure(self, scenario: str | None, fault: str | None, interval_s: float | None) -> None:
        if scenario is not None:
            if scenario not in SCENARIOS:
                raise ValueError(f"unknown scenario '{scenario}'")
            if scenario != self.scenario:
                self._pos = 0
            self.scenario = scenario
        if fault in FAULTS or fault in (None, "none", ""):
            self.fault = None if fault in (None, "none", "") else fault
        else:
            raise ValueError(f"unknown fault '{fault}'")
        if interval_s is not None:
            self.interval = max(0.2, min(float(interval_s), 10.0))

    def _next(self) -> tuple[str, float]:
        plan = SCENARIOS[self.scenario]
        total = sum(n for _, n in plan)
        pos = self._pos % total
        self._pos += 1
        for phase, n in plan:
            if pos < n:
                return phase, (pos + 0.5) / n
            pos -= n
        return "steady", 0.5

    def step(self) -> dict:
        phase, progress = self._next()
        with self.ctx.db.session() as s:
            w = self.sim.window(phase, self.fault, progress)
            ev = ingest_window(self.ctx, s, w, f"live:{self.scenario}")
            decision = self.ctx.agent.decide(s, ev)
            if self.ticks % 100 == 0:
                prune(self.ctx, s)
            payload = {"event": event_dict(ev, include_samples=True), "decision": decision}
        self.ticks += 1
        self.ctx.hub.publish({"type": "telemetry", "data": payload})
        return payload

    async def _loop(self) -> None:
        while self.running:
            try:
                await asyncio.to_thread(self.step)
                self.last_error = None
            except Exception as exc:  # keep the simulator alive; surface the error in status
                self.last_error = f"{type(exc).__name__}: {exc}"
                log.exception("simulation step failed")
            await asyncio.sleep(self.interval)

    def start(self, scenario=None, fault=None, interval_s=None) -> dict:
        self.configure(scenario, fault, interval_s)
        if not self.running:
            self.running, self.started_at = True, time.time()
            self._task = asyncio.get_running_loop().create_task(self._loop())
        self.ctx.hub.publish({"type": "simulation", "data": self.status()})
        return self.status()

    async def stop(self) -> dict:
        self.running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None
        self.ctx.hub.publish({"type": "simulation", "data": self.status()})
        return self.status()
