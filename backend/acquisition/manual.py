"""Strict manual telemetry validation; never fills omitted readings."""
from backend.edge.simulator import WINDOW
import math

def validate_manual(payload: dict) -> dict:
    required = ("rpm", "rpm_trend", "current_a", "temperature_c", "load_pct", "samples")
    missing = [k for k in required if k not in payload or payload[k] is None]
    if missing: raise ValueError("Missing required fields: " + ", ".join(missing))
    try:
        values = {k: float(payload[k]) for k in required if k != "samples"}
        samples = [float(x) for x in payload["samples"]]
    except (TypeError, ValueError): raise ValueError("All telemetry values and vibration samples must be numeric")
    if any(not math.isfinite(v) for v in values.values()) or any(not math.isfinite(v) for v in samples): raise ValueError("Telemetry values must be finite numbers")
    limits = {"rpm": (0,10000), "rpm_trend":(-5000,5000), "current_a":(0,500), "temperature_c":(-50,300), "load_pct":(0,200)}
    for key,(low,high) in limits.items():
        if not low <= values[key] <= high: raise ValueError(f"{key} must be between {low} and {high}")
    if len(samples) != WINDOW: raise ValueError(f"vibration samples must contain exactly {WINDOW} values at 1 kHz; received {len(samples)}")
    if any(not -1000 <= v <= 1000 for v in samples): raise ValueError("vibration samples must be between -1000 and 1000")
    source=payload.get("source","manual")
    if source not in ("manual","plc"): raise ValueError("source must be manual or plc")
    return {**values, "samples": samples, "source": source, "is_simulated": False, "decide": True}
