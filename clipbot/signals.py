"""Cheap, model-free signals: audio energy (pattern interrupts, laughter, hype) and scene cuts."""
from __future__ import annotations

import subprocess

import numpy as np


class AudioSignal:
    """Loudness curve in dB, z-scored against the speaker's own voiced baseline."""

    def __init__(self, path, hop: float = 0.25, sr: int = 8000):
        cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr),
               "-f", "s16le", "-"]
        raw = subprocess.run(cmd, capture_output=True, check=True).stdout
        self._init(np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0, sr, hop)

    @classmethod
    def from_array(cls, x: np.ndarray, sr: int, hop: float = 0.25) -> "AudioSignal":
        obj = cls.__new__(cls)
        obj._init(x.astype(np.float32), sr, hop)
        return obj

    def _init(self, x, sr, hop):
        n = max(1, int(sr * hop))
        k = len(x) // n
        if k == 0:
            self.db = np.full(1, -90.0)
        else:
            frames = x[: k * n].reshape(k, n)
            self.db = 20 * np.log10(np.sqrt((frames ** 2).mean(1)) + 1e-9)
        self.hop = hop
        voiced = self.db[self.db > -50]
        base = voiced if voiced.size else self.db
        self.mu = float(base.mean())
        self.sd = float(base.std() + 1e-6)

    def _slice(self, t0: float, t1: float) -> np.ndarray:
        a = int(max(0.0, t0) / self.hop)
        b = max(a + 1, int(max(0.0, t1) / self.hop))
        return self.db[a:b]

    def z(self, t0: float, t1: float) -> float:
        s = self._slice(t0, t1)
        return float((s.mean() - self.mu) / self.sd) if s.size else 0.0

    def peak_z(self, t0: float, t1: float) -> float:
        s = self._slice(t0, t1)
        return float((s.max() - self.mu) / self.sd) if s.size else 0.0


def scene_cuts(path) -> list[float]:
    try:
        from scenedetect import ContentDetector, detect
        return [s[0].get_seconds() for s in detect(str(path), ContentDetector())]
    except Exception:
        return []
