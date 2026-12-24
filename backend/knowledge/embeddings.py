"""Embedding backends for semantic similarity.

* SentenceTransformerBackend - preferred (sentence-transformers, e.g. all-MiniLM-L6-v2).
* HashingBackend             - dependency-free lexical fallback (signed feature hashing of normalised
                               unigrams/bigrams/char-trigrams). It captures lexical overlap, NOT deep
                               semantics; the dashboard shows which backend is active.
"""
from __future__ import annotations

import hashlib
import logging
import re
from abc import ABC, abstractmethod

import numpy as np

log = logging.getLogger("promeus.embeddings")

_STOP = set("a an the of in on at to is are was be been being it its this that these those and or for with as by from during while when "
            "do does did not no don t doesn can could should would will may might must very just than then so such into over under".split())
_ALIAS = {
    "start": "startup", "starting": "startup", "started": "startup", "startups": "startup", "spinup": "startup", "start-up": "startup",
    "stop": "shutdown", "stopping": "shutdown", "spindown": "shutdown", "shut": "shutdown",
    "transients": "transient", "temporary": "transient", "brief": "transient", "momentary": "transient", "temporal": "transient",
    "vibrations": "vibration", "vibrating": "vibration", "vibe": "vibration",
    "heavy": "load", "loaded": "load", "loads": "load",
    "faults": "fault", "failure": "fault", "failures": "fault", "defect": "fault",
    "bearings": "bearing", "motors": "motor", "excessive": "high", "elevated": "high", "large": "high",
}


# Domain anchor terms identify *which* condition/fault a concept is about; they are weighted higher so that
# "startup" vs "shutdown" (same wording otherwise) do not collapse into duplicates in the lexical fallback.
_ANCHORS = {"startup", "shutdown", "load", "bearing", "imbalance", "looseness", "thermal", "temperature", "overheating",
            "misalignment", "steady", "resonance", "mechanical"}


def _tokens(text: str) -> list[str]:
    text = text.lower().replace("start-up", "startup").replace("spin-up", "startup").replace("shut-down", "shutdown")
    out = []
    for w in re.findall(r"[a-z0-9]+", text):
        if w in _STOP:
            continue
        w = _ALIAS.get(w, w)
        if len(w) > 4 and w.endswith("ing"):
            w = w[:-3]
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(_ALIAS.get(w, w))
    return out


class EmbeddingBackend(ABC):
    name: str
    dim: int
    default_match_threshold: float
    default_duplicate_threshold: float

    @abstractmethod
    def embed(self, texts: list[str]) -> np.ndarray: ...

    def embed_one(self, text: str) -> np.ndarray:
        return self.embed([text])[0]

    def info(self) -> dict:
        return {"name": self.name, "dim": self.dim, "match_threshold": self.default_match_threshold,
                "duplicate_threshold": self.default_duplicate_threshold}


class HashingBackend(EmbeddingBackend):
    name = "hashing-lexical"
    dim = 1024
    default_match_threshold = 0.45
    default_duplicate_threshold = 0.70

    def _h(self, s: str) -> tuple[int, float]:
        d = hashlib.blake2b(s.encode(), digest_size=8).digest()
        v = int.from_bytes(d, "little")
        return v % self.dim, 1.0 if (v >> 40) & 1 else -1.0

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            toks = _tokens(t)
            feats: list[tuple[str, float]] = [(f"u:{w}", 2.2 if w in _ANCHORS else 1.0) for w in toks]
            feats += [(f"b:{a}_{b}", 0.7) for a, b in zip(toks, toks[1:])]
            feats += [(f"c:{w[j:j+3]}", 0.25) for w in toks if len(w) > 3 for j in range(len(w) - 2)]
            for f, wgt in feats:
                idx, sign = self._h(f)
                out[i, idx] += sign * wgt
            n = np.linalg.norm(out[i])
            if n > 0:
                out[i] /= n
        return out


class SentenceTransformerBackend(EmbeddingBackend):
    name = "sentence-transformers"
    default_match_threshold = 0.55
    default_duplicate_threshold = 0.80

    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer  # heavy import, optional
        self.model_name = model_name
        self.model = SentenceTransformer(model_name)
        self.dim = int(self.model.get_sentence_embedding_dimension())
        self.name = f"sentence-transformers:{model_name.split('/')[-1]}"

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, normalize_embeddings=True), dtype=np.float32)


def create_embedder(kind: str = "auto", model_name: str = "sentence-transformers/all-MiniLM-L6-v2") -> EmbeddingBackend:
    if kind in ("auto", "sentence_transformers"):
        try:
            return SentenceTransformerBackend(model_name)
        except Exception as exc:  # not installed / model not downloadable offline
            if kind == "sentence_transformers":
                log.warning("sentence-transformers requested but unavailable (%s); using hashing fallback", exc)
            else:
                log.info("sentence-transformers unavailable (%s); using hashing fallback", type(exc).__name__)
    return HashingBackend()
