"""Vector search: FAISS (inner product on L2-normalised vectors) with a NumPy fallback."""
from __future__ import annotations

import numpy as np

try:  # pragma: no cover - import guard
    import faiss
    HAVE_FAISS = True
except Exception:  # pragma: no cover
    faiss = None
    HAVE_FAISS = False


class VectorIndex:
    def __init__(self, ids: list[int], matrix: np.ndarray, use_faiss: bool | None = None):
        self.ids = list(ids)
        self.matrix = np.ascontiguousarray(matrix, dtype=np.float32) if len(ids) else np.zeros((0, 1), dtype=np.float32)
        self.use_faiss = HAVE_FAISS if use_faiss is None else (use_faiss and HAVE_FAISS)
        self.backend = "faiss" if self.use_faiss else "numpy"
        self._index = None
        if self.use_faiss and len(self.ids):
            self._index = faiss.IndexFlatIP(self.matrix.shape[1])
            self._index.add(self.matrix)

    def search(self, vec: np.ndarray, k: int = 5) -> list[tuple[int, float]]:
        if not self.ids:
            return []
        k = min(k, len(self.ids))
        q = np.ascontiguousarray(vec.reshape(1, -1), dtype=np.float32)
        if self._index is not None:
            scores, idx = self._index.search(q, k)
            return [(self.ids[i], float(s)) for s, i in zip(scores[0], idx[0]) if i >= 0]
        scores = (self.matrix @ q[0])
        order = np.argsort(-scores)[:k]
        return [(self.ids[i], float(scores[i])) for i in order]
