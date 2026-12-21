"""Gameplay event detector via on-screen text OCR (roadmap step 6, EXPERIMENTAL).

No published accuracy exists for any CoD/Warzone detector and Overwolf's auto-highlight does not cover
CoD, so this is a bet: OCR the regions where kill/streak banners appear and score words like
ELIMINATED / SQUAD WIPE / KILLSTREAK. It stays OFF by default and must pass the gate in the roadmap
(precision and recall >= 0.8 on 20 hand-labelled matches, see scripts/label_gameplay.py) before
`signals.gameplay` is enabled. OCR backend is optional (rapidocr-onnxruntime); without it this module
returns None and the pipeline proceeds unchanged.
"""
from __future__ import annotations

import re

import numpy as np

HOP = 0.5
# (weight, regex) on upper-cased OCR text
EVENTS = [
    (1.0, r"ELIMINAT"), (1.0, r"DOWNED"), (2.0, r"SQUAD\s*WIPE|WIPED"), (2.5, r"TRIPLE|QUAD|MEGA|MULTI\s*KILL"),
    (2.0, r"KILLSTREAK|STREAK"), (1.5, r"HEADSHOT|LONGSHOT"), (3.0, r"VICTORY|BOOYAH|WINNER|NUKE"),
    (1.5, r"\+\s?\d{2,3}\b"),
]
# fractional regions (x0, y0, x1, y1): centre banner, lower-centre, top-right feed
REGIONS = [(0.25, 0.30, 0.75, 0.55), (0.30, 0.60, 0.70, 0.85), (0.65, 0.05, 1.0, 0.35)]

_OCR = None


def ocr_engine():
    global _OCR
    if _OCR is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _OCR = RapidOCR()
        except Exception:
            _OCR = False
    return _OCR or None


def score_text(text: str) -> float:
    up = text.upper()
    return float(sum(w for w, rx in EVENTS if re.search(rx, up)))


def read_regions(img) -> str:
    eng = ocr_engine()
    if eng is None:
        return ""
    h, w = img.shape[:2]
    parts = []
    for x0, y0, x1, y1 in REGIONS:
        crop = img[int(h * y0):int(h * y1), int(w * x0):int(w * x1)]
        res, _ = eng(crop)
        parts += [r[1] for r in (res or [])]
    return " ".join(parts)


def curve(path, duration: float, step: float = HOP):
    """Per-step event score over the video, or None when OCR is unavailable."""
    if ocr_engine() is None:
        return None
    from .vision import read_frames
    times = np.arange(0, duration, step)
    out = np.zeros(len(times))
    for i, t in enumerate(times):
        fr = read_frames(path, [t], width=960)[0]
        if fr is not None:
            out[i] = score_text(read_regions(fr))
    return out


def to_events_grid(c: np.ndarray, n: int, step: float = HOP, hop: float = 0.25) -> np.ndarray:
    """Resample onto events.py's grid and smooth so a banner lifts the surrounding seconds."""
    g = np.zeros(n)
    for i, v in enumerate(c):
        j = int(i * step / hop)
        g[j:j + int(step / hop)] = v
    k = int(3 / hop)
    g = np.convolve(g, np.ones(k) / k, mode="same")
    return g / (np.percentile(g, 95) + 1e-6) if g.max() > 0 else g
