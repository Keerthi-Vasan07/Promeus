"""Train + INT8-quantise the edge classifier with NumPy (no heavy dependencies; fully reproducible).

Training data is SYNTHETIC (backend/edge/simulator.py). Startup/shutdown transients are deliberately
NOT in the training set: a frozen model that has never seen a startup transient will flag it as an anomaly,
which is the exact situation PROMEUS' feedback loop is designed to handle at the agent layer.

Run:  python -m ml.training.train_numpy
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from backend.edge.features import FEATURE_NAMES, extract_features, to_vector
from backend.edge.model import Int8EdgeModel
from backend.edge.preprocessing import preprocess
from backend.edge.simulator import FAULTS, MotorSimulator

OUT = Path(__file__).resolve().parents[1] / "exported_models"


def make_dataset(n_per_class: int, seed: int):
    sim = MotorSimulator(seed)
    X, y = [], []
    for i in range(n_per_class):
        w = sim.window("steady" if i % 5 < 3 else "high_load")
        X.append(to_vector(extract_features(preprocess(w.samples), w.temperature_c, w.current_a))); y.append(0)
    weights = {"bearing": 0.34, "imbalance": 0.34, "looseness": 0.2, "overheating": 0.12}
    for f in FAULTS:
        for i in range(int(n_per_class * weights[f])):
            w = sim.window("steady" if i % 2 == 0 else "high_load", fault=f)
            X.append(to_vector(extract_features(preprocess(w.samples), w.temperature_c, w.current_a))); y.append(1)
    return np.array(X), np.array(y)


def _forward(X, P):
    h1 = np.maximum(X @ P["W1"] + P["b1"], 0)
    h2 = np.maximum(h1 @ P["W2"] + P["b2"], 0)
    return h1, h2, h2 @ P["W3"] + P["b3"]


def train_float(Xn, y, epochs=300, lr=0.01, seed=0):
    rng = np.random.default_rng(seed)
    sizes = [Xn.shape[1], 16, 8, 2]
    P = {}
    for i in range(3):
        P[f"W{i+1}"] = rng.normal(0, np.sqrt(2 / sizes[i]), (sizes[i], sizes[i + 1]))
        P[f"b{i+1}"] = np.zeros(sizes[i + 1])
    m = {k: np.zeros_like(v) for k, v in P.items()}; v2 = {k: np.zeros_like(v) for k, v in P.items()}
    t = 0
    for ep in range(epochs):
        idx = rng.permutation(len(Xn))
        for s in range(0, len(idx), 128):
            b = idx[s:s + 128]; xb, yb = Xn[b], y[b]
            h1, h2, z = _forward(xb, P)
            z = z - z.max(1, keepdims=True); pr = np.exp(z); pr /= pr.sum(1, keepdims=True)
            d3 = pr.copy(); d3[np.arange(len(b)), yb] -= 1; d3 /= len(b)
            g = {"W3": h2.T @ d3, "b3": d3.sum(0)}
            d2 = (d3 @ P["W3"].T) * (h2 > 0); g["W2"] = h1.T @ d2; g["b2"] = d2.sum(0)
            d1 = (d2 @ P["W2"].T) * (h1 > 0); g["W1"] = xb.T @ d1; g["b1"] = d1.sum(0)
            t += 1
            for k in P:
                m[k] = 0.9 * m[k] + 0.1 * g[k]; v2[k] = 0.999 * v2[k] + 0.001 * g[k] ** 2
                P[k] -= lr * (m[k] / (1 - 0.9 ** t)) / (np.sqrt(v2[k] / (1 - 0.999 ** t)) + 1e-8)
    return P


def quantise(P, mean, std, Xn):
    s_in = 6.0 / 127
    h1, h2, _ = _forward(Xn, P)
    acts = [h1.max(), h2.max()]
    out = {"mean": mean, "std": std, "s_in": np.float64(s_in)}
    s_prev = s_in
    for i in range(1, 4):
        W, b = P[f"W{i}"], P[f"b{i}"]
        sw = np.abs(W).max() / 127
        out[f"W{i}"] = np.clip(np.round(W / sw), -127, 127).astype(np.int8)
        out[f"b{i}"] = np.round(b / (s_prev * sw)).astype(np.int32)
        out[f"sw{i}"] = np.float64(sw)
        sact = (acts[i - 1] / 127) if i < 3 else 1.0
        out[f"sact{i}"] = np.float64(sact)
        s_prev = sact
    return out


def train_and_export(path: Path | None = None, seed: int = 11) -> dict:
    path = Path(path) if path else OUT / "edge_model_int8.npz"
    path.parent.mkdir(parents=True, exist_ok=True)
    X, y = make_dataset(1500, seed)
    Xt, yt = make_dataset(400, seed + 1000)
    mean, std = X.mean(0), X.std(0) + 1e-6
    Xn = np.clip((X - mean) / std, -6, 6)
    P = train_float(Xn, y)
    Q = quantise(P, mean, std, Xn)
    Int8EdgeModel.save(Q, path)
    model = Int8EdgeModel.load(path)
    pred = np.array([1 if model.predict(v).label == "anomaly" else 0 for v in Xt])
    _, _, zf = _forward(np.clip((Xt - mean) / std, -6, 6), P)
    pf = zf.argmax(1)
    sim = MotorSimulator(seed + 2000)
    def rate(phase, fault=None, n=200):
        hits = 0
        for _ in range(n):
            w = sim.window(phase, fault)
            f = extract_features(preprocess(w.samples), w.temperature_c, w.current_a)
            hits += model.predict(to_vector(f)).label == "anomaly"
        return hits / n
    report = {
        "dataset": "synthetic (backend/edge/simulator.py) - NOT real sensor data",
        "train_samples": int(len(y)), "test_samples": int(len(yt)),
        "float_test_accuracy": float((pf == yt).mean()), "int8_test_accuracy": float((pred == yt).mean()),
        "int8_float_agreement": float((pred == pf).mean()),
        "anomaly_rate_on_unseen_conditions": {
            "startup_transient (unseen)": rate("startup"), "shutdown_transient (unseen)": rate("shutdown"),
            "steady_normal": rate("steady"), "high_load_normal": rate("high_load"),
            "bearing_fault": rate("steady", "bearing"), "imbalance_fault": rate("high_load", "imbalance"),
        },
        "features": FEATURE_NAMES, "model_static_stats": model.static_stats(),
    }
    (path.parent / "edge_model_report.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    rep = train_and_export()
    print(json.dumps(rep, indent=2))
    sys.exit(0)
