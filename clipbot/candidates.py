"""Sentence-aligned candidate windows + non-max suppression."""
from __future__ import annotations

from .models import Candidate, Sentence


def generate(sentences: list[Sentence], source_id: str, creator: str, cfg: dict) -> list[Candidate]:
    lo, hi = cfg["clips"]["min_seconds"], cfg["clips"]["max_seconds"]
    out = []
    for i in range(len(sentences)):
        for j in range(i, len(sentences)):
            d = sentences[j].end - sentences[i].start
            if d > hi:
                break
            if d >= lo:
                out.append(Candidate(source_id, creator, sentences[i].start, sentences[j].end,
                                     sentences[i: j + 1]))
    return out


def overlap(a: Candidate, b: Candidate) -> float:
    inter = max(0.0, min(a.end, b.end) - max(a.start, b.start))
    return inter / max(1e-6, min(a.duration, b.duration))


def nms(cands: list[Candidate], k: int, thresh: float = 0.35) -> list[Candidate]:
    keep: list[Candidate] = []
    for c in sorted(cands, key=lambda c: c.score, reverse=True):
        if all(overlap(c, o) < thresh for o in keep):
            keep.append(c)
        if len(keep) >= k:
            break
    return keep
