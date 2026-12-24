"""Compile the C reference (DSP + INT8 MLP) with gcc and verify it against the Python pipeline on simulated windows.

    python embedded/tests/run_parity.py            # host build, double precision
    python embedded/tests/run_parity.py --float    # float32 build (what an FPU MCU would use)
This verifies numerical consistency of the C implementation on a HOST compiler. It is not an on-device test.
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.config import get_settings  # noqa: E402
from backend.edge.features import FEATURE_NAMES, extract_features, to_vector  # noqa: E402
from backend.edge.model import Int8EdgeModel  # noqa: E402
from backend.edge.preprocessing import preprocess  # noqa: E402
from backend.edge.simulator import MotorSimulator  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--float", action="store_true")
    ap.add_argument("-n", type=int, default=120)
    a = ap.parse_args()
    cc = shutil.which("gcc") or shutil.which("cc") or shutil.which("clang")
    if not cc:
        print("SKIPPED: no C compiler found")
        return 77
    exe = Path(tempfile.mkdtemp()) / "parity"
    cmd = [cc, "-O2", "-std=c99", "-D_GNU_SOURCE", "-Wall", "-Wextra", "-o", str(exe), str(ROOT / "embedded/tests/parity_main.c"),
           str(ROOT / "embedded/dsp/dsp.c"), str(ROOT / "embedded/model/int8_mlp.c"), "-lm"] + (["-DPROMEUS_USE_FLOAT"] if a.float else [])
    comp = subprocess.run(cmd, capture_output=True, text=True)
    if comp.returncode != 0:
        print(comp.stderr)
        return 1
    model = Int8EdgeModel.load(get_settings().edge_model_path)
    sim, lines, expect = MotorSimulator(99), [], []
    plan = [("steady", None), ("high_load", None), ("startup", None), ("shutdown", None), ("steady", "bearing"), ("high_load", "imbalance"), ("steady", "looseness"), ("steady", "overheating")]
    for i in range(a.n):
        ph, fl = plan[i % len(plan)]
        w = sim.window(ph, fl)
        lines.append(" ".join(f"{v:.9g}" for v in w.samples) + f" {w.temperature_c:.9g} {w.current_a:.9g}")
        f = to_vector(extract_features(preprocess(w.samples), w.temperature_c, w.current_a))
        p = model.predict(f)
        expect.append((f, p.anomaly_prob, 1 if p.label == "anomaly" else 0))
    out = subprocess.run([str(exe)], input="\n".join(lines) + "\n", capture_output=True, text=True).stdout.strip().splitlines()
    assert len(out) == a.n, f"C program produced {len(out)} lines"
    rel_tol = 5e-3 if a.float else 1e-6
    worst = 0.0
    mism = flips = 0
    worst_feat, zcr_err = "", 0.0
    for (f, p, lab), line in zip(expect, out):
        vals = [float(v) for v in line.split()]
        cf, cp, cl = np.array(vals[:12]), vals[12], int(vals[13])
        rel = np.abs(cf - f) / (np.abs(f) + 1e-9)
        zcr_err = max(zcr_err, abs(cf[9] - f[9]))
        rel[9] = 0.0                                              # discrete feature: checked in absolute quanta below
        k = int(np.argmax(rel))
        if rel[k] > worst:
            worst, worst_feat = float(rel[k]), FEATURE_NAMES[k]
        mism += abs(cp - p) > (5e-2 if a.float else 1e-4)
        flips += cl != lab
    mode = "float32" if a.float else "double"
    print(f"C vs Python ({mode}, {a.n} simulated windows): max relative feature error {worst:.2e} ({worst_feat}); zero_cross_rate max abs error {zcr_err:.4f} (1 quantum = {1/254:.4f}); probability mismatches {mism}; label flips {flips}")
    zcr_ok = zcr_err <= 2.01 / 254                                  # at most two near-zero sign flips per window
    ok = (worst < rel_tol and mism == 0 and flips == 0 and zcr_ok) if not a.float else (flips <= max(1, a.n // 100) and zcr_ok)
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
