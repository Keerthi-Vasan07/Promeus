"""Tools the agent can select. Each tool computes a real result from the telemetry window (or is explicitly marked simulated)."""
from __future__ import annotations

import numpy as np

from backend.edge.preprocessing import preprocess
from backend.edge.simulator import FS, RATED_RPM


def rms_trend_check(req) -> dict:
    x = preprocess(np.asarray(req.samples))
    seg = [float(np.sqrt(np.mean(s ** 2))) for s in np.array_split(x, 4)]
    slope = float(np.polyfit(range(4), seg, 1)[0])
    return {"segment_rms_g": [round(v, 3) for v in seg], "slope_g_per_segment": round(slope, 4), "trend": "rising" if slope > 0.02 else "falling" if slope < -0.02 else "flat"}


def spectrum_analysis(req) -> dict:
    x = preprocess(np.asarray(req.samples))
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    freqs = np.fft.rfftfreq(len(x), 1 / FS)
    top = np.argsort(-spec[1:])[:3] + 1
    return {"top_peaks_hz": [round(float(freqs[i]), 1) for i in top], "top_peaks_mag": [round(float(spec[i]), 2) for i in top],
            "kurtosis": round(req.features["kurtosis"], 2), "crest_factor": round(req.features["crest_factor"], 2)}


def rpm_trend_check(req) -> dict:
    state = "accelerating" if req.rpm_trend > 50 else "decelerating" if req.rpm_trend < -50 else "stable"
    return {"rpm": round(req.rpm, 1), "rpm_trend_rpm_s": round(req.rpm_trend, 1), "state": state, "fraction_of_rated": round(req.rpm / RATED_RPM, 2)}


def vibration_decay_check(req) -> dict:
    x = preprocess(np.asarray(req.samples))
    a, b = np.array_split(x, 2)
    r1, r2 = float(np.sqrt(np.mean(a ** 2))), float(np.sqrt(np.mean(b ** 2)))
    return {"first_half_rms_g": round(r1, 3), "second_half_rms_g": round(r2, 3), "decaying": r2 < r1 * 0.95}


def temperature_check(req) -> dict:
    return {"temperature_c": round(req.temperature_c, 1), "margin_to_safety_limit_c": round(90.0 - req.temperature_c, 1)}


def escalate_to_operator(req) -> dict:
    return {"simulated": True, "queued": True, "message": f"Operator notification queued for condition '{req.condition}' (simulated, no real notification sent)."}


def schedule_maintenance(req) -> dict:
    return {"simulated": True, "ticket": "SIMULATED-TICKET", "note": "No external maintenance system is connected."}


TOOLS = {
    "rms_trend_check": rms_trend_check, "spectrum_analysis": spectrum_analysis, "rpm_trend_check": rpm_trend_check,
    "vibration_decay_check": vibration_decay_check, "temperature_check": temperature_check,
    "escalate_to_operator": escalate_to_operator, "schedule_maintenance": schedule_maintenance,
}


def run_tool(name: str, req) -> dict:
    fn = TOOLS.get(name)
    if fn is None:
        return {"error": f"unknown tool {name}"}
    try:
        return fn(req)
    except Exception as exc:  # a failing tool must never break a decision
        return {"error": f"{type(exc).__name__}: {exc}"}
