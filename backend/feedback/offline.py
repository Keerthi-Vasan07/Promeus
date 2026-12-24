"""Non-Ollama analysis clients. Both are clearly NOT LLMs.

* OfflineDemoLLM - tiny keyword rules so the dashboard can be explored without Ollama (select with FEEDBACK_BACKEND=offline_demo).
* ScriptedLLM    - returns pre-written structured analyses; used by tests and the synthetic experiments.
"""
from __future__ import annotations

import json
import re

from backend.constants import CONDITION_ALIASES
from backend.feedback.ollama_client import LLMClient, LLMMalformed, LLMResponse, LLMUnavailable

_CLASS_TEXT = {
    "motor_startup": ("Startup Transient Vibration", "Temporary vibration observed during motor startup."),
    "motor_shutdown": ("Shutdown Transient Vibration", "Temporary vibration observed while the motor spins down."),
    "high_load": ("High Load Vibration Variation", "Vibration level changes while the motor runs under heavy load."),
}


def _feedback_text(user: str, meta: dict | None) -> str:
    if meta and meta.get("feedback_text"):
        return meta["feedback_text"]
    m = re.search(r"<feedback>\s*(.*?)\s*</feedback>", user, re.S)
    return m.group(1) if m else user


class OfflineDemoLLM(LLMClient):
    backend = "offline_demo"
    model = "offline-demo-keyword-rules (not an LLM)"
    is_real = False

    def health(self) -> dict:
        return {"available": True, "model": self.model, "models": [], "model_present": True,
                "note": "Keyword-rule demo analyzer. Not Ollama. Set FEEDBACK_BACKEND=ollama for real analysis."}

    def generate_json(self, system, user, schema, meta=None) -> LLMResponse:
        text = _feedback_text(user, meta)
        t = text.lower()
        cond = next((k for k, al in CONDITION_ALIASES.items() if any(a in t for a in al)), "")
        if any(k in t for k in ("temperature", "overheat", "thermal")):
            obs = "elevated_temperature"
        elif any(k in t for k in ("spike", "impulse", "impact")):
            obs = "high_vibration_spikes"
        elif any(k in t for k in ("sustained", "continuous", "persistent", "permanent", "always")) and re.search(r"vibrat|bearing|noise", t):
            obs = "sustained_high_vibration"
        elif re.search(r"vibrat|noise|bearing", t):
            obs = "temporary_high_vibration" if (cond in ("motor_startup", "motor_shutdown", "high_load") or re.search(r"transient|temporar|brief", t)) else "sustained_high_vibration"
        else:
            obs = "none_or_other"
        negated = re.search(r"(don'?t|do not|not|never)\s+(\w+\s+){0,2}(flag|classify|fault|alarm|treat|call)", t)
        suppress = negated or re.search(r"\b(normal|expected|acceptable|harmless|ignore)\b", t)
        alert = re.search(r"\b(flag|escalate|alarm|critical|must be flagged|always flag)\b", t) and not negated
        if alert:
            behavior = "escalate_to_operator" if "escalate" in t else "flag_fault"
        elif suppress:
            behavior = "observe_before_fault_classification" if (re.search(r"immediately|every|before|transient|wait|temporar", t) or cond in ("motor_startup", "motor_shutdown")) else "continue_monitoring"
        else:
            behavior = "no_change"
        intent = "question" if "?" in text else ("correction" if (suppress or alert) else ("new_knowledge" if cond else "other"))
        classes = (meta or {}).get("classes", [])
        matched = ""
        for c in classes:
            words = [w for w in re.findall(r"[a-z]+", c["name"].lower()) if len(w) > 4 and w not in ("fault", "mechanical")]
            if words and any(w in t for w in words):
                matched = c["code"]
                break
        data = {"intent": intent, "condition": cond, "observation": obs, "recommended_behavior": behavior,
                "summary": text[:160], "matched_class_code": matched, "proposes_new_class": False, "new_class_name": "",
                "new_class_description": "", "parent_class_code": "", "possible_duplicate_class_code": "",
                "conflicts_with_existing": False, "conflict_description": "", "confidence": 0.5}
        if not matched and cond in _CLASS_TEXT and obs == "temporary_high_vibration":
            data.update(proposes_new_class=True, new_class_name=_CLASS_TEXT[cond][0], new_class_description=_CLASS_TEXT[cond][1])
        return LLMResponse(json.dumps(data), data, 0.0, 1, self.model)


class ScriptedLLM(LLMClient):
    """Deterministic stand-in keyed by exact feedback text. Entries: dict | Exception | str (malformed text)."""
    backend = "scripted"
    model = "scripted-analysis (synthetic test double, not an LLM)"
    is_real = False

    def __init__(self, script: dict):
        self.script, self.calls = dict(script), 0

    def health(self) -> dict:
        return {"available": True, "model": self.model, "models": [], "model_present": True}

    def generate_json(self, system, user, schema, meta=None) -> LLMResponse:
        self.calls += 1
        text = _feedback_text(user, meta)
        entry = self.script.get(text)
        if entry is None:
            raise LLMMalformed(f"no scripted analysis for: {text[:60]!r}")
        if isinstance(entry, Exception):
            raise entry
        if isinstance(entry, str):
            raise LLMMalformed(f"malformed model output: {entry[:60]!r}")
        return LLMResponse(json.dumps(entry), dict(entry), 0.0, 1, self.model)


class UnavailableLLM(LLMClient):
    backend = "unavailable"
    model = "none"

    def health(self) -> dict:
        return {"available": False, "model": self.model, "models": [], "model_present": False, "error": "unavailable (test double)"}

    def generate_json(self, system, user, schema, meta=None) -> LLMResponse:
        raise LLMUnavailable("LLM backend unavailable")
