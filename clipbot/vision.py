"""Vision: opening gate (roadmap step 2) and VLM judge (step 3).

The audio/text picker is blind: it chose blurry floor pans because they were loud. Evidence (KuaiHL
ablation) says visual features matter most for livestream highlights. Two stages, cheapest first:

  1. Opening gate  - OpenCV only. Sharpness/entropy/face of the first seconds, judged against
                     PERCENTILES OF THE SAME VIDEO (a fixed blur threshold is dataset-specific).
  2. VLM judge     - 4-8 sampled frames + transcript to an Ollama vision model, only for top-N
                     windows. Returns interest/opening scores and a one-line factual description
                     that the title generator is allowed to use.
Both are priors until the eval harness (clip eval) shows a lift; each has a config switch.
"""
from __future__ import annotations

import base64
import hashlib
import os
import json
import re

import cv2
import numpy as np
import requests

_FACE = None


def _face_model():
    global _FACE
    if _FACE is None:
        from .facemodel import cascade
        _FACE = cascade() or False
    return _FACE


def read_frames(path, times, width: int = 320):
    cap = cv2.VideoCapture(str(path))
    out = []
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000)
        ok, fr = cap.read()
        if not ok:
            out.append(None)
            continue
        h, w = fr.shape[:2]
        out.append(cv2.resize(fr, (width, int(h * width / w))) if w != width else fr)
    cap.release()
    return out


def frame_stats(img) -> dict:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    sharp = float(cv2.Laplacian(g, cv2.CV_64F).var())
    hist = np.bincount(g.ravel(), minlength=256).astype(float)
    p = hist[hist > 0] / hist.sum()
    ent = float(-(p * np.log2(p)).sum())
    fm = _face_model()
    faces = fm.detectMultiScale(g, 1.2, 5, minSize=(max(24, g.shape[1] // 14),) * 2) if fm else []
    area = max((fw * fh for _, _, fw, fh in faces), default=0) / float(g.shape[0] * g.shape[1])
    return {"sharp": sharp, "entropy": ent, "bright": float(g.mean()), "faces": int(len(faces)),
            "face_area": float(area)}


class VideoNorm:
    """Per-video reference distribution: ~48 frames spread over the whole video."""

    def __init__(self, path, duration: float, n: int = 48):
        times = np.linspace(duration * 0.02, duration * 0.98, n)
        st = [frame_stats(f) for f in read_frames(path, times) if f is not None]
        self.sharp = np.array([s["sharp"] for s in st]) if st else np.array([1.0])
        self.entropy = np.array([s["entropy"] for s in st]) if st else np.array([5.0])

    def pct(self, key: str, v: float) -> float:
        a = getattr(self, key)
        return float((a < v).mean())


def opening_quality(path, start: float, norm: VideoNorm, span: float = 3.0) -> dict:
    """Score the first `span` seconds of a window. Returns {q: 0..1, fail: bool, why: [...]}."""
    ts = [start + 0.3, start + span / 2, start + span]
    fr = [f for f in read_frames(path, ts) if f is not None]
    if not fr:
        return {"q": 0.5, "fail": False, "why": ["unreadable"]}
    st = [frame_stats(f) for f in fr]
    sharp = float(np.mean([norm.pct("sharp", s["sharp"]) for s in st]))
    ent = float(np.mean([norm.pct("entropy", s["entropy"]) for s in st]))
    face = max(s["face_area"] for s in st)
    dark = min(s["bright"] for s in st) < 18
    q = 0.45 * sharp + 0.2 * ent + 0.35 * min(1.0, face * 12)
    why = []
    blurry = sum(norm.pct("sharp", s["sharp"]) < 0.2 for s in st) >= 2
    flat = np.mean([s["entropy"] for s in st]) < 3.2
    if blurry and face < 0.01:
        why.append("blurry opening, no face")
    if flat:
        why.append("flat/empty opening")
    if dark:
        why.append("dark opening")
    return {"q": round(q, 3), "fail": bool(why), "why": why, "face": round(face, 4)}


# ---------------------------------------------------------------- VLM judge
VLM_PREFERENCE = ["qwen3-vl:8b", "qwen2.5vl:7b", "minicpm-v:8b", "gemma3:12b", "gemma4:26b"]

VLM_SYSTEM = """You judge a candidate short clip from sampled frames (in time order) plus a noisy transcript.
Be strict; most candidates are average. Return ONLY JSON:
{"opening": 0-10, "interest": 0-10, "subject_clear": true/false, "what_happens": "<=20 words, only what the frames or text show"}
- opening: would the FIRST frame stop a scroll? Clear subject/face/action = high. Blurry, dark, empty, or a pan over nothing = low.
- interest: is something specific and watchable happening (reaction, conflict, surprise, skill, funny moment)?
- what_happens: plain facts. Do NOT guess names, motives or outcomes you cannot see."""


def pick_model(cfg: dict, base: str | None = None) -> str | None:
    vc = cfg.get("vision", {})
    want = [vc["model"]] if vc.get("model") else VLM_PREFERENCE
    try:
        root = (base or cfg["llm"]["base_url"]).replace("/v1", "").rstrip("/")
        have = {m["name"] for m in requests.get(f"{root}/api/tags", timeout=4).json().get("models", [])}
    except Exception:
        return None
    return next((m for m in want if m in have), None)


def backend(cfg: dict) -> str | None:
    """'anthropic' when a key is set (fast, cheap), else 'ollama' (CPU-only machines: ~5 min per window)."""
    vc = cfg.get("vision", {})
    want = vc.get("backend", "auto")
    if want in ("auto", "anthropic") and os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if want == "anthropic":
        return None
    return "ollama" if want in ("auto", "ollama") and vc.get("local", False) else None


def _ask_anthropic(cfg: dict, model: str, imgs: list[str], text: str) -> str:
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": i}} for i in imgs]
    content.append({"type": "text", "text": text})
    r = requests.post("https://api.anthropic.com/v1/messages",
                      headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                      json={"model": model, "max_tokens": 300, "temperature": 0.1, "system": VLM_SYSTEM,
                            "messages": [{"role": "user", "content": content}]},
                      timeout=cfg.get("vision", {}).get("timeout", 240))
    r.raise_for_status()
    return r.json()["content"][0]["text"]


def _ask_ollama(cfg: dict, model: str, imgs: list[str], text: str) -> str:
    root = cfg["llm"]["base_url"].replace("/v1", "").rstrip("/")
    r = requests.post(f"{root}/api/chat", json={
        "model": model, "stream": False, "think": False, "format": "json", "keep_alive": "20m",
        "options": {"temperature": 0.1, "num_ctx": 4096 + 1024 * len(imgs)},  # images overflow a small context -> 400
        "messages": [{"role": "system", "content": VLM_SYSTEM}, {"role": "user", "content": text, "images": imgs}]},
        timeout=cfg.get("vision", {}).get("timeout", 600))
    r.raise_for_status()
    return r.json()["message"]["content"]


def _jpeg_b64(img) -> str:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return base64.b64encode(buf.tobytes()).decode()


def judge(cands, path, cfg: dict, store, log=print) -> int:
    """Sets features vlm_interest/vlm_opening (0..1) and c.vlm_desc. Returns number judged."""
    vc = cfg.get("vision", {})
    if not vc.get("vlm", True) or not cands:
        return 0
    be = backend(cfg)
    if be is None:
        log("[yellow]vision: VLM off (no ANTHROPIC_API_KEY, vision.local false); opening gate only[/]")
        return 0
    model = vc.get("hosted_model", "claude-haiku-5-5") if be == "anthropic" else pick_model(cfg)
    if not model:
        log("[yellow]vision: no VLM installed in Ollama (ollama pull qwen3-vl:8b); gate only[/]")
        return 0
    lc, n_fr, done = cfg["llm"], int(vc.get("frames", 6)), 0
    for c in cands:
        ts = np.linspace(c.start + 0.3, c.end - 0.5, n_fr)
        frames = [f for f in read_frames(path, ts, width=int(vc.get("frame_width", 448))) if f is not None]
        if len(frames) < 3:
            continue
        imgs = [_jpeg_b64(f) for f in frames]
        key = hashlib.sha256((be + model + VLM_SYSTEM + c.text[:600] + "".join(i[:200] + i[-200:] for i in imgs))
                             .encode()).hexdigest()
        data = store.cache_get(key)
        if data is None:
            try:
                text = f"Transcript: {c.text[:600] or '(little speech)'}"
                txt = (_ask_anthropic if be == "anthropic" else _ask_ollama)(cfg, model, imgs, text)
                m = re.search(r"\{.*\}", txt, re.S)
                data = json.loads(m.group(0))
                store.cache_put(key, data)
            except Exception as e:  # noqa: BLE001 - VLM is an enhancer, never a single point of failure
                store.log("*", "vlm_error", str(e)[:300])
                continue
        try:
            c.features["vlm_opening"] = min(1.0, max(0.0, float(data.get("opening", 5)) / 10))
            c.features["vlm_interest"] = min(1.0, max(0.0, float(data.get("interest", 5)) / 10))
            c.features["vlm_subject"] = 1.0 if data.get("subject_clear") else 0.0
            c.vlm_desc = str(data.get("what_happens") or "")[:200]
            done += 1
        except (TypeError, ValueError):
            continue
    return done
