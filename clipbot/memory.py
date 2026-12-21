"""Neural memory: embeds every posted clip; new candidates are scored by similarity to past winners."""
from __future__ import annotations

import hashlib
import re

import numpy as np


def _hash_vec(text: str, d: int = 512) -> np.ndarray:
    v = np.zeros(d, np.float32)
    toks = re.findall(r"[a-z0-9']+", text.lower())
    for a, b in zip(toks, toks[1:] + [""]):
        for g in (a, f"{a} {b}"):
            v[int(hashlib.md5(g.encode()).hexdigest(), 16) % d] += 1.0
    n = np.linalg.norm(v)
    return v / n if n else v


class Embedder:
    def __init__(self, model_name: str):
        self.name = "hash512"
        self.model = None
        try:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer(model_name)
            self.name = model_name
        except Exception:
            pass  # zero-dependency fallback still gives lexical similarity

    def encode(self, texts: list[str]) -> np.ndarray:
        if self.model is not None:
            return np.asarray(self.model.encode(texts, normalize_embeddings=True), dtype=np.float32)
        return np.stack([_hash_vec(t) for t in texts])


def affinity(v: np.ndarray, V: np.ndarray | None, R: np.ndarray | None, k: int = 5):
    """Similarity-weighted reward of the k nearest past clips -> (expected_reward, confidence)."""
    if V is None or len(V) == 0:
        return 0.5, 0.0
    sims = V @ v
    idx = np.argsort(-sims)[:k]
    w = np.exp(sims[idx] * 8)
    return float((w * R[idx]).sum() / w.sum()), float(max(0.0, sims[idx[0]]))
