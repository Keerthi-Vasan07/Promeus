"""Central configuration: environment variables with an optional .env file."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(ROOT / ".env")


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, default))


def _i(name: str, default: int) -> int:
    return int(os.getenv(name, default))


def _b(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _s(name: str, default: str) -> str:
    return os.getenv(name, default)


@dataclass(frozen=True)
class ValidationConfig:
    """All validation parameters are configurable; nothing is hard-coded in the engine."""

    trust_threshold: float = 0.70
    required_confirmations: int = 3          # distinct independent sources (including the submitter)
    regression_tasks: int = 20
    max_success_drop: float = 0.02           # 2 % absolute drop triggers rollback
    rollback_enabled: bool = True
    validation_enabled: bool = True          # False only for the controlled "unrestricted" experiment
    rollback_on_safety_regression: bool = True
    min_context_events: int = 1
    w_reliability: float = 0.35
    w_context: float = 0.20
    w_consistency: float = 0.20
    w_quality: float = 0.10
    w_corroboration: float = 0.15

    @staticmethod
    def from_env() -> "ValidationConfig":
        return ValidationConfig(
            trust_threshold=_f("TRUST_THRESHOLD", 0.70),
            required_confirmations=_i("REQUIRED_CONFIRMATIONS", 3),
            regression_tasks=_i("REGRESSION_TASKS", 20),
            max_success_drop=_f("MAX_SUCCESS_DROP", 0.02),
            rollback_enabled=_b("ROLLBACK_ENABLED", True),
        )


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _s("DATABASE_URL", f"sqlite:///{(ROOT / 'data' / 'promeus.db').as_posix()}"))
    ollama_base_url: str = field(default_factory=lambda: _s("OLLAMA_BASE_URL", "http://localhost:11434"))
    feedback_model: str = field(default_factory=lambda: _s("FEEDBACK_MODEL", "qwen3:4b"))
    feedback_backend: str = field(default_factory=lambda: _s("FEEDBACK_BACKEND", "ollama"))  # ollama | offline_demo
    ollama_timeout_s: float = field(default_factory=lambda: _f("OLLAMA_TIMEOUT_S", 90))
    ollama_retries: int = field(default_factory=lambda: _i("OLLAMA_RETRIES", 2))
    foundation_backend: str = field(default_factory=lambda: _s("FOUNDATION_BACKEND", "rules"))  # rules | ollama
    foundation_model: str = field(default_factory=lambda: _s("FOUNDATION_MODEL", "qwen3:4b"))
    embedding_backend: str = field(default_factory=lambda: _s("EMBEDDING_BACKEND", "auto"))  # auto | sentence_transformers | hashing
    embedding_model: str = field(default_factory=lambda: _s("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"))
    class_match_threshold: float | None = field(default_factory=lambda: float(os.environ["CLASS_MATCH_THRESHOLD"]) if "CLASS_MATCH_THRESHOLD" in os.environ else None)
    class_duplicate_threshold: float | None = field(default_factory=lambda: float(os.environ["CLASS_DUPLICATE_THRESHOLD"]) if "CLASS_DUPLICATE_THRESHOLD" in os.environ else None)
    edge_model_path: Path = field(default_factory=lambda: Path(_s("EDGE_MODEL_PATH", str(ROOT / "ml" / "exported_models" / "edge_model_int8.npz"))))
    foundation_artifact_path: Path = field(default_factory=lambda: Path(_s("FOUNDATION_ARTIFACT_PATH", str(ROOT / "ml" / "exported_models" / "foundation_reasoner_v1.json"))))
    sim_interval_s: float = field(default_factory=lambda: _f("SIM_INTERVAL_S", 1.0))
    cors_origins: tuple = field(default_factory=lambda: tuple(o.strip() for o in _s("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()))
    log_level: str = field(default_factory=lambda: _s("LOG_LEVEL", "INFO"))
    sensor_retention: int = field(default_factory=lambda: _i("SENSOR_RETENTION", 3000))
    validation: ValidationConfig = field(default_factory=ValidationConfig.from_env)


def get_settings() -> Settings:
    return Settings()
