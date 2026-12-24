"""Runs only when a REAL Ollama server with the configured model is reachable; otherwise SKIPPED (never faked)."""
import pytest

from backend.config import get_settings
from backend.feedback.analyzer import FeedbackAnalyzer
from backend.feedback.ollama_client import OllamaClient

st = get_settings()
client = OllamaClient(st.ollama_base_url, st.feedback_model, timeout=120, retries=1)
health = client.health()
pytestmark = [pytest.mark.ollama, pytest.mark.skipif(not (health["available"] and health["model_present"]),
                                                      reason=f"real Ollama/{st.feedback_model} not reachable at {st.ollama_base_url}")]


def test_live_connection():
    assert client.health()["model_present"]


def test_live_structured_analysis_of_startup_feedback():
    out = FeedbackAnalyzer(client).analyze("High vibration during motor startup is normal. Don't classify every startup vibration as a fault.",
                                           [{"code": "F002", "name": "Bearing Wear", "description": "Impulsive vibration from bearings."}])
    assert out.status == "ok"
    assert out.parsed.condition and out.parsed.recommended_behavior in ("observe_before_fault_classification", "continue_monitoring")
