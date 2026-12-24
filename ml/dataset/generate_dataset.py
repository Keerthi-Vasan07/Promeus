"""Generate the SYNTHETIC labelled dataset (feature vectors) used to train the edge model.

    python -m ml.dataset.generate_dataset --n 2000 --out ml/dataset/synthetic_features.npz
No real sensor data is involved. Labels: 0 = normal (steady / high load), 1 = anomaly (bearing, imbalance, looseness, overheating).
"""
import argparse
from pathlib import Path

import numpy as np

from backend.edge.features import FEATURE_NAMES
from ml.training.train_numpy import make_dataset

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=2000); ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--out", default=str(Path(__file__).with_name("synthetic_features.npz")))
    a = ap.parse_args()
    X, y = make_dataset(a.n, a.seed)
    np.savez_compressed(a.out, X=X, y=y, feature_names=np.array(FEATURE_NAMES))
    print(f"wrote {a.out}: X{X.shape}, anomalies={int(y.sum())}")
