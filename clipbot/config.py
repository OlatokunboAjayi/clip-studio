"""Config loading: defaults deep-merged with clip.yaml."""
from __future__ import annotations

import copy
from pathlib import Path

import yaml

DEFAULTS: dict = {
    "workdir": "./workspace",
    "whisper": {"model": "small", "device": "auto", "compute_type": "int8", "language": None},
    "signals": {"scenes": False, "motion": True, "chat": True, "gameplay": False},
    "vision": {"gate": True, "vlm": True, "backend": "auto", "local": False, "model": None,
               "hosted_model": "claude-haiku-5-5", "frames": 4, "frame_width": 384,
               "top_n": 6, "weight": 1.0, "gate_weight": 1.0, "timeout": 600},
    "titles": {"facts_first": True},
    "tiktok": {"enabled": False, "dry_run": True, "privacy": "SELF_ONLY", "disable_comment": False,
               "disable_duet": False, "disable_stitch": False, "privacy_url": "", "terms_url": "",
               "demo_video": ""},
    "clips": {"min_seconds": 20, "max_seconds": 50, "per_video": 6, "shortlist": 12,
              "min_per_video": 2, "max_per_video": 12, "minutes_per_clip": 5.0},
    "moments": {"weight": 2.0},
    "llm": {
        "enabled": True,
        "base_url": "http://localhost:11434/v1",  # Ollama: free + local
        "model": "qwen2.5:7b-instruct",
        "api_key": "ollama",
        "timeout": 180,
    },
    "embeddings": {"model": "sentence-transformers/all-MiniLM-L6-v2"},
    "render": {
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "crf": 26,
        "maxrate": "3M",
        "bufsize": "6M",
        "preset": "veryfast",
        "font": "Segoe UI Black",
        "hook_font": "Bahnschrift SemiBold Condensed",
        "emphasis": "#7CFFB2",
        "punch_in": 1.10,
        "progress_bar": True,
        "hook_seconds": 2.9,
        "hook_persist": True,
        "font_size": 70,
        "highlight": "#FFE600",
        "loudness": -14,
        "teaser": True,
        "face_track": True,
        "layout": "auto",
        "min_face_coverage": 0.35,
        "music": None,
        "music_db": -18,
    },
    "learning": {"explore_rate": 0.2, "pooled_prior_weight": 0.5, "prior_strength": 25.0},
    "guardrails": {
        "daily_cap": 3,
        "min_gap_minutes": 180,
        "pause_if_reward_below": 0.25,
        "pause_window": 5,
        "blocklist": [],
    },
    "youtube": {"client_secrets": "./secrets/client_secret.json", "category_id": "22",
                "sync_after_hours": 48},
    "creators": [],
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(path: str | Path = "clip.yaml") -> dict:
    p = Path(path)
    user = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
    cfg = _merge(DEFAULTS, user or {})
    root = p.resolve().parent if p.exists() else Path.cwd()
    cfg["_root"] = str(root)
    cfg["workdir"] = str((root / cfg["workdir"]).resolve())
    return cfg


def creator(cfg: dict, name: str) -> dict:
    for c in cfg["creators"]:
        if c["name"] == name:
            return c
    return {"name": name}


def rel(cfg: dict, p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else Path(cfg["_root"]) / q
