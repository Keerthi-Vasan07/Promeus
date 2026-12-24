"""INT8 edge classifier (Normal / Anomaly).

Host reference implementation of the quantised MLP that is later exported to TensorFlow Lite Micro.
Weights are int8 (per-tensor symmetric), accumulation is int32, activations are re-quantised to int8.
This is a *frozen* artifact: PROMEUS never modifies it (see evaluation/integrity.py for SHA-256 checks).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

LABELS = ("normal", "anomaly")


@dataclass
class EdgePrediction:
    label: str
    anomaly_prob: float
    confidence: float


class Int8EdgeModel:
    def __init__(self, params: dict):
        self.p = params
        self.mean = params["mean"].astype(np.float64)
        self.std = params["std"].astype(np.float64)
        self.layers = []
        for i in range(1, 4):
            self.layers.append((params[f"W{i}"].astype(np.int32), params[f"b{i}"].astype(np.int64),
                                float(params[f"sw{i}"]), float(params[f"sact{i}"])))
        self.s_in = float(params["s_in"])

    @classmethod
    def load(cls, path: str | Path) -> "Int8EdgeModel":
        with np.load(path, allow_pickle=False) as z:
            return cls({k: z[k] for k in z.files})

    @staticmethod
    def save(params: dict, path: str | Path) -> None:
        np.savez(path, **params)

    # ---- inference -----------------------------------------------------------
    def logits(self, vec: np.ndarray) -> np.ndarray:
        xn = np.clip((vec - self.mean) / self.std, -6, 6)
        q = np.clip(np.round(xn / self.s_in), -127, 127).astype(np.int32)
        s_prev = self.s_in
        out = None
        for i, (W, b, sw, sact) in enumerate(self.layers):
            acc = q @ W + b
            if i < 2:
                q = np.clip(np.round(np.maximum(acc, 0) * (s_prev * sw / sact)), 0, 127).astype(np.int32)
                s_prev = sact
            else:
                out = acc.astype(np.float64) * (s_prev * sw)
        return out

    def predict(self, vec: np.ndarray) -> EdgePrediction:
        z = self.logits(vec)
        z = z - z.max()
        e = np.exp(z)
        prob = e / e.sum()
        p_anom = float(prob[1])
        label = "anomaly" if p_anom >= 0.5 else "normal"
        return EdgePrediction(label, p_anom, max(p_anom, 1 - p_anom))

    # ---- deployment statistics (computed, not measured on hardware) -----------
    def static_stats(self) -> dict:
        weights = sum(W.size for W, *_ in self.layers)
        biases = sum(b.size for _, b, *_ in self.layers) * 4
        widths = [self.layers[0][0].shape[0]] + [W.shape[1] for W, *_ in self.layers]
        return {
            "parameters": int(weights + sum(b.size for _, b, *_ in self.layers)),
            "int8_weight_bytes": int(weights), "int32_bias_bytes": int(biases),
            "estimated_flash_bytes": int(weights + biases + 4 * 12 * 2),
            "estimated_activation_arena_bytes": int(2 * max(widths) * 4 + sum(widths)),
            "note": "Computed from tensor shapes on the host; NOT a measurement on an MCU.",
        }
