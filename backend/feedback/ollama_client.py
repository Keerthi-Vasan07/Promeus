"""Ollama client with structured (JSON-schema) output, retries, timeouts and error classification."""
from __future__ import annotations

import json
import logging
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx

log = logging.getLogger("promeus.ollama")


class LLMError(Exception):
    pass


class LLMUnavailable(LLMError):
    """Server unreachable, model missing, or HTTP failure."""


class LLMTimeout(LLMUnavailable):
    pass


class LLMMalformed(LLMError):
    """Response received but not parseable as the required JSON object."""


@dataclass
class LLMResponse:
    text: str
    data: dict
    latency_ms: float
    attempts: int
    model: str


class LLMClient(ABC):
    backend: str = "unknown"
    model: str = "unknown"
    is_real: bool = False

    @abstractmethod
    def health(self) -> dict: ...

    @abstractmethod
    def generate_json(self, system: str, user: str, schema: dict, meta: dict | None = None) -> LLMResponse: ...


_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def extract_json(text: str) -> dict:
    """Tolerant extraction: strips <think> blocks and code fences, then locates the outermost JSON object."""
    if not isinstance(text, str) or not text.strip():
        raise LLMMalformed("empty response")
    t = _THINK.sub("", text).strip()
    t = _FENCE.sub("", t).strip()
    try:
        obj = json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find("{"), t.rfind("}")
        if a == -1 or b <= a:
            raise LLMMalformed(f"no JSON object found in response: {text[:120]!r}")
        try:
            obj = json.loads(t[a:b + 1])
        except json.JSONDecodeError as exc:
            raise LLMMalformed(f"invalid JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise LLMMalformed("JSON root is not an object")
    return obj


class OllamaClient(LLMClient):
    backend = "ollama"
    is_real = True

    def __init__(self, base_url: str, model: str, timeout: float = 90.0, retries: int = 2,
                 transport: httpx.BaseTransport | None = None, sleep=time.sleep):
        self.base_url, self.model, self.timeout, self.retries = base_url.rstrip("/"), model, timeout, retries
        self.transport, self._sleep = transport, sleep

    def _http(self, timeout: float | None = None) -> httpx.Client:
        return httpx.Client(base_url=self.base_url, timeout=timeout or self.timeout, transport=self.transport)

    def health(self) -> dict:
        try:
            with self._http(5.0) as c:
                r = c.get("/api/tags")
                r.raise_for_status()
                names = [m.get("name", "") for m in r.json().get("models", [])]
            base = self.model.split(":")[0]
            present = self.model in names or (":" not in self.model and any(n.split(":")[0] == base for n in names))
            return {"available": True, "base_url": self.base_url, "model": self.model, "models": names, "model_present": present}
        except Exception as exc:
            return {"available": False, "base_url": self.base_url, "model": self.model, "models": [], "model_present": False,
                    "error": f"{type(exc).__name__}: {exc}"}

    def generate_json(self, system: str, user: str, schema: dict, meta: dict | None = None) -> LLMResponse:
        payload = {"model": self.model, "stream": False, "format": schema, "think": False,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                   "options": {"temperature": 0, "num_predict": 700}}
        last: Exception = LLMUnavailable("no attempt made")
        t_start = time.perf_counter()
        for attempt in range(1, self.retries + 2):
            try:
                with self._http() as c:
                    r = c.post("/api/chat", json=payload)
                    if r.status_code == 400 and "think" in r.text.lower() and "think" in payload:
                        payload.pop("think")                      # model without thinking support
                        r = c.post("/api/chat", json=payload)
                    if r.status_code == 404:
                        raise LLMUnavailable(f"model '{self.model}' not found on Ollama server (run: ollama pull {self.model})")
                    r.raise_for_status()
                    text = r.json().get("message", {}).get("content", "")
                data = extract_json(text)
                return LLMResponse(text, data, (time.perf_counter() - t_start) * 1000, attempt, self.model)
            except LLMUnavailable:
                raise                                          # e.g. model not pulled: retrying cannot help
            except httpx.TimeoutException as exc:
                last = LLMTimeout(f"Ollama timed out after {self.timeout}s: {exc}")
            except httpx.TransportError as exc:
                last = LLMUnavailable(f"Ollama unreachable at {self.base_url}: {exc}")
            except httpx.HTTPStatusError as exc:
                last = LLMUnavailable(f"Ollama HTTP {exc.response.status_code}")
            except LLMMalformed as exc:
                last = exc
            except (ValueError, KeyError) as exc:
                last = LLMMalformed(f"unexpected response structure: {exc}")
            log.warning("ollama attempt %d/%d failed: %s", attempt, self.retries + 1, last)
            if attempt <= self.retries and not isinstance(last, LLMMalformed):
                self._sleep(min(0.5 * 2 ** (attempt - 1), 4.0))   # exponential back-off for transport errors
        raise last
