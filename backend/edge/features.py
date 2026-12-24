"""Time/frequency feature extraction on a 128-sample window."""
from __future__ import annotations

import numpy as np

from backend.edge.simulator import FS, RATED_CURRENT_A

FEATURE_NAMES = [
    "rms", "peak", "crest_factor", "kurtosis", "skewness", "dominant_freq_hz",
    "spectral_centroid_hz", "low_band_ratio", "high_band_ratio", "zero_cross_rate",
    "temperature_norm", "current_ratio",
]


def extract_features(x: np.ndarray, temperature_c: float, current_a: float) -> dict:
    n = len(x)
    rms = float(np.sqrt(np.mean(x ** 2))) + 1e-12
    peak = float(np.max(np.abs(x)))
    var = float(np.var(x)) + 1e-12
    centered = x - np.mean(x)
    kurt = float(np.mean(centered ** 4) / var ** 2)
    skew = float(np.mean(centered ** 3) / var ** 1.5)
    spec = np.abs(np.fft.rfft(x * np.hanning(n)))
    freqs = np.fft.rfftfreq(n, 1 / FS)
    power = spec ** 2
    total = float(power[1:].sum()) + 1e-12
    dom = float(freqs[1:][np.argmax(spec[1:])])
    centroid = float((freqs[1:] * spec[1:]).sum() / (spec[1:].sum() + 1e-12))
    low = float(power[(freqs >= 3) & (freqs < 60)].sum() / total)
    high = float(power[freqs >= 150].sum() / total)
    zcr = float(np.mean(np.abs(np.diff(np.sign(x)))) / 2)
    return {
        "rms": rms, "peak": peak, "crest_factor": peak / rms, "kurtosis": kurt, "skewness": skew,
        "dominant_freq_hz": dom, "spectral_centroid_hz": centroid, "low_band_ratio": low,
        "high_band_ratio": high, "zero_cross_rate": zcr,
        "temperature_norm": temperature_c / 100.0, "current_ratio": current_a / RATED_CURRENT_A,
    }


def to_vector(features: dict) -> np.ndarray:
    return np.array([features[k] for k in FEATURE_NAMES], dtype=np.float64)
