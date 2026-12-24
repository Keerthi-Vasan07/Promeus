"""Signal conditioning: DC removal, linear detrend, causal 2nd-order Butterworth band-pass (3-400 Hz).

A causal IIR (sosfilt) is used on purpose: it is what an MCU would run (CMSIS-DSP biquad cascade).
"""
from __future__ import annotations

import numpy as np
from scipy import signal

from backend.edge.simulator import FS

_SOS = signal.butter(2, [3.0, 400.0], btype="bandpass", fs=FS, output="sos")
_ZI = signal.sosfilt_zi(_SOS)


def preprocess(samples: np.ndarray) -> np.ndarray:
    x = np.asarray(samples, dtype=np.float64)
    x = signal.detrend(x, type="linear")
    y, _ = signal.sosfilt(_SOS, x, zi=_ZI * x[0])
    return y
