"""Moment detection for content where sentences don't carry the story: gameplay, IRL, reactions.

Model-free curve from loudness onsets (build-up -> burst), speech-rate jumps and scene cuts.
Peaks become candidate windows with a build-up before and a short payoff after, so a clip
ends right after the moment instead of dragging on.
"""
from __future__ import annotations

import numpy as np

from .models import Candidate, Sentence, Word

HOP = 0.25
HOOKS = [""]


def _smooth(x: np.ndarray, k: int) -> np.ndarray:
    return x if k <= 1 else np.convolve(x, np.ones(k) / k, mode="same")


def motion(path) -> np.ndarray:
    """Frame-difference energy at 4 fps (one value per HOP): how much the picture changes."""
    import subprocess
    w, h = 64, 36
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-an", "-vf",
                          f"fps={1 / HOP:g},scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    n = len(raw) // (w * h)
    if n < 3:
        return np.zeros(1)
    f = np.frombuffer(raw[: n * w * h], dtype=np.uint8).reshape(n, w * h).astype(np.float32)
    d = np.abs(np.diff(f, axis=0)).mean(1)
    return np.concatenate([[0.0], d])


def _fit(a, n: int) -> np.ndarray:
    out = np.zeros(n)
    a = np.asarray(a, float)[:n]
    out[:len(a)] = a
    return out


def curve(audio, words, cuts, vis=None, chat=None, game=None) -> np.ndarray:
    z = (audio.db - audio.mu) / audio.sd
    n = len(z)
    short, base = _smooth(z, int(1.0 / HOP)), _smooth(z, int(12 / HOP))
    rise = np.clip(short - base, 0, None)               # sudden louder than the last ~12 s
    rate = np.zeros(n)
    if words:
        cnt = np.zeros(n)
        for w in words:
            cnt[min(n - 1, int(w.start / HOP))] += 1
        jump = np.clip(_smooth(cnt, int(3 / HOP)) - _smooth(cnt, int(20 / HOP)), 0, None)
        rate = jump / (jump.std() + 1e-6)
    cd = np.zeros(n)
    for t in cuts:
        cd[min(n - 1, int(t / HOP))] += 1
    cd = _smooth(cd, int(2 / HOP)) * (2 / HOP)
    m = 0.55 * rise + 0.25 * np.clip(short, 0, None) + 0.2 * rate + 0.3 * cd
    if vis is not None and len(vis) > 8:
        v = np.zeros(n)
        v[: min(n, len(vis))] = vis[:n]
        vs, vb = _smooth(v, int(1.0 / HOP)), _smooth(v, int(12 / HOP))
        vr = np.clip(vs - vb, 0, None)                  # sudden action / camera whip vs the last ~12 s
        m = m + 0.4 * vr / (np.percentile(vr, 90) + 1e-6)
    if chat is not None and len(chat) > 8:               # chat velocity, already shifted to the action
        m = m + 0.5 * _fit(chat, n)
    if game is not None and len(game) > 8:               # OCR banners (experimental, off by default)
        m = m + 0.6 * _fit(game, n)
    return m / (np.percentile(m, 90) + 1e-6)             # ~1.0 = a top-decile moment


def peaks(m: np.ndarray, n: int, min_sep: float = 25.0, floor: float = 1.15) -> list[float]:
    m, out, w = m.copy(), [], int(min_sep / HOP)
    for _ in range(n):
        i = int(np.argmax(m))
        if m[i] < floor:
            break
        out.append(i * HOP)
        m[max(0, i - w): i + w] = 0
    return out


def windows(pks, total: float, lo: float, hi: float, sentences, sid: str, creator: str):
    """Two shapes per peak: long build-up, and tight build-up with a longer payoff."""
    out, seen = [], set()
    for p in pks:
        for lead, tail in ((26.0, 12.0), (18.0, 18.0)):
            s, e = max(0.0, p - lead), min(total, p + tail)
            if e - s < lo:                                  # near an edge: borrow from the other side
                s, e = max(0.0, e - lo), min(total, max(e, s + lo))
            if e - s > hi or e - s < lo * 0.9 or (round(s), round(e)) in seen:
                continue
            seen.add((round(s), round(e)))
            ss = [x for x in sentences if x.start >= s - 0.3 and x.end <= e + 0.3]
            textless = density(ss, e - s) < SPEECH_WPM
            if not ss:
                ss = [Sentence([Word("...", s, e, 0.5)])]
            c = Candidate(sid, creator, s, e, ss)
            c.peak_t, c.textless = p, textless
            out.append(c)
    return out


def tag(c, m: np.ndarray) -> None:
    """Moment strength + where the payoff lands. Best when the peak sits ~70% into the clip."""
    a, b = int(c.start / HOP), max(int(c.start / HOP) + 1, int(c.end / HOP))
    seg = m[a:b]
    if not seg.size:
        c.features["moment"], c.features["peak_t"] = 0.0, c.start
        return
    i = int(np.argmax(seg))
    pos = (i * HOP) / max(1e-6, c.duration)
    c.features["moment"] = float(np.tanh(seg[i] / 2.5) * np.exp(-(((pos - 0.7) / 0.28) ** 2)))
    c.features["peak_t"] = c.start + i * HOP
    c.peak_t = c.features["peak_t"]


SPEECH_WPM = 60.0   # below this a window has no story to quote (ambient / game voice-over)


def density(sentences, dur: float) -> float:
    real = [w for x in sentences for w in x.words if w.text != "..."]
    return len(real) / max(1e-6, dur / 60.0)


def is_textless(c) -> bool:
    return bool(getattr(c, "textless", False))


def moment_hook(c) -> str:
    return ""


def clip_count(total: float, cfg: dict) -> tuple[int, int]:
    """Clips scale with source length: ~1 per `minutes_per_clip`, clamped. Returns (k, shortlist)."""
    cl = cfg["clips"]
    k = int(round(total / 60.0 / cl.get("minutes_per_clip", 8.0)))
    k = max(cl.get("min_per_video", 2), min(cl.get("max_per_video", 12), k))
    return k, max(cl["shortlist"], 2 * k)
