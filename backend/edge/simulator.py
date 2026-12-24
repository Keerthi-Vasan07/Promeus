"""Motor vibration SIMULATOR.

Everything produced here is synthetic. It is NOT real sensor acquisition. The simulator
produces 128-sample accelerometer windows (1 kHz) plus scalar telemetry so that the exact
same processing/decision pipeline can later be fed by ESP32/STM32 hardware.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

FS = 1000.0            # Hz
WINDOW = 128           # samples per window (0.128 s)
RATED_RPM = 1480.0
RATED_CURRENT_A = 10.0
PHASES = ("steady", "high_load", "startup", "shutdown")
FAULTS = ("bearing", "imbalance", "looseness", "overheating")


@dataclass
class TelemetryWindow:
    samples: np.ndarray
    rpm: float
    rpm_trend: float          # rpm / s
    current_a: float
    temperature_c: float
    load_pct: float
    phase: str                # simulator ground truth (NOT visible to the agent)
    fault: str | None
    ts: float

    def to_payload(self) -> dict:
        return {
            "samples": [round(float(v), 5) for v in self.samples],
            "rpm": round(self.rpm, 2), "rpm_trend": round(self.rpm_trend, 2),
            "current_a": round(self.current_a, 3), "temperature_c": round(self.temperature_c, 2),
            "load_pct": round(self.load_pct, 2),
        }


class MotorSimulator:
    def __init__(self, seed: int | None = None):
        self.rng = np.random.default_rng(seed)

    def _u(self, a, b):
        return float(self.rng.uniform(a, b))

    def window(self, phase: str = "steady", fault: str | None = None, progress: float | None = None) -> TelemetryWindow:
        rng = self.rng
        t = np.arange(WINDOW) / FS
        phi = self._u(0, 2 * np.pi)
        p = self._u(0.05, 0.95) if progress is None else float(np.clip(progress, 0.0, 1.0))
        trend = 0.0
        if phase == "steady":
            rpm = RATED_RPM + rng.normal(0, 4); load = self._u(50, 70)
            amp1, sigma = self._u(0.14, 0.22), self._u(0.06, 0.10); temp = self._u(48, 58)
            current = RATED_CURRENT_A * (0.1 + 0.9 * load / 100) + rng.normal(0, 0.2)
        elif phase == "high_load":
            rpm = RATED_RPM * 0.985 + rng.normal(0, 4); load = self._u(85, 100)
            amp1, sigma = self._u(0.22, 0.32), self._u(0.09, 0.13); temp = self._u(60, 72)
            current = RATED_CURRENT_A * (0.1 + 0.9 * load / 100) + rng.normal(0, 0.2)
        elif phase in ("startup", "shutdown"):
            q = p if phase == "startup" else 1 - p
            rpm = RATED_RPM * (0.12 + 0.78 * q); trend = self._u(250, 600) * (1 if phase == "startup" else -1)
            load = self._u(30, 60); temp = self._u(35, 50)
            current = RATED_CURRENT_A * ((5.5 - 3.8 * q) if phase == "startup" else 1.2) + rng.normal(0, 0.3)
            amp1 = self._u(0.7, 1.2) * (1.1 - 0.5 * q) * (1.0 if phase == "startup" else 0.85)
            sigma = self._u(0.15, 0.25)
        else:
            raise ValueError(f"unknown phase {phase!r}")
        f1 = max(rpm, 60.0) / 60.0
        x = amp1 * np.sin(2 * np.pi * f1 * t + phi) + 0.35 * amp1 * np.sin(2 * np.pi * 2 * f1 * t + 2 * phi)
        if phase in ("startup", "shutdown"):                       # structural resonance excited by speed sweep
            x += self._u(0.25, 0.45) * np.sin(2 * np.pi * self._u(35, 48) * t + self._u(0, 6.28))
        x += rng.normal(0, sigma, WINDOW)
        if fault:
            sev = self._u(0.8, 1.3)
            if fault == "bearing":                                  # periodic impacts + resonance ringing
                period = max(int(FS / (3.58 * f1)), 6)
                start = int(rng.integers(0, period))
                for k in range(start, WINDOW, period):
                    tau = np.arange(WINDOW - k) / FS
                    x[k:] += sev * self._u(0.9, 1.6) * np.exp(-tau / 0.003) * np.sin(2 * np.pi * 320 * tau)
            elif fault == "imbalance":
                x += sev * self._u(0.7, 1.2) * np.sin(2 * np.pi * f1 * t + phi)
            elif fault == "looseness":
                for h in (2, 3, 4):
                    x += sev * 0.45 / h * np.sin(2 * np.pi * h * f1 * t + self._u(0, 6.28))
                x += sev * 0.25 * np.sin(2 * np.pi * 0.5 * f1 * t)
                x = np.clip(x, -1.6 * sev, 1.6 * sev) + rng.normal(0, 0.05, WINDOW)
            elif fault == "overheating":
                temp = self._u(96, 112); current *= 1.12; x += rng.normal(0, 0.03, WINDOW)
            else:
                raise ValueError(f"unknown fault {fault!r}")
        return TelemetryWindow(x.astype(np.float64), float(rpm), float(trend), float(current), float(temp), float(load), phase, fault, time.time())
