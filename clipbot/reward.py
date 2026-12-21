"""Reward from real post outcomes (roadmap step 4), normalised so channel size does not leak in.

Raw views are a poor learning signal (hundreds of posts per arm to see a 20% lift), so every term is
a RATIO to the channel's own trailing median over the last N posts, squashed to [0, 1].
"""
from __future__ import annotations

import json
import math
import statistics

TRAIL = 20


def _sig(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def trailing(rows, n: int = TRAIL) -> dict:
    """rows: dicts/Rows with a JSON `metrics` field, newest first. Medians of the last n posts."""
    ms = []
    for r in rows[:n]:
        try:
            ms.append(json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"])
        except Exception:
            continue
    ms = [m for m in ms if m]

    def med(key, default):
        v = [float(m[key]) for m in ms if m.get(key) is not None]
        return statistics.median(v) if len(v) >= 3 else default
    return {"views": med("views", 500.0), "avp": med("averageViewPercentage", 45.0),
            "engaged": med("engagedViews", None), "n": len(ms)}


def norm_reward(m: dict, trail: dict) -> tuple[float, dict]:
    views = float(m.get("views") or 0)
    vt = _sig(math.log((views + 1) / (trail["views"] + 1)))
    parts = {"views_ratio": round(vt, 3)}
    avp = m.get("averageViewPercentage")
    if avp is not None:
        parts["avp_rel"] = round(_sig((float(avp) - trail["avp"]) / 15.0), 3)
    if m.get("engagedViews") is not None and trail.get("engaged"):
        parts["engaged_ratio"] = round(_sig(math.log((float(m["engagedViews"]) + 1) / (trail["engaged"] + 1))), 3)
    curve = m.get("curve") or []
    if curve:
        hook = [r[2] for r in curve if r[0] <= 0.15] or [curve[0][2]]
        parts["hook_hold"] = round(max(0.0, min(1.0, sum(hook) / len(hook))), 3)
        parts["overall_rel"] = round(max(0.0, min(1.0, sum(r[2] for r in curve) / len(curve))), 3)
    w = {"views_ratio": 0.3, "avp_rel": 0.25, "engaged_ratio": 0.15, "hook_hold": 0.2, "overall_rel": 0.1}
    tot = sum(w[k] for k in parts)
    r = sum(w[k] * v for k, v in parts.items()) / tot if tot else 0.5
    return max(0.0, min(1.0, r)), parts


def velocity(samples: list[dict]) -> float | None:
    """Early velocity: views at ~1h vs the channel's usual 1h views is the cheapest early signal.
    samples: [{'age_h':1,'views':n},...]; returns views per hour at the latest age (None if no data)."""
    if not samples:
        return None
    s = max(samples, key=lambda x: x["age_h"])
    return float(s["views"]) / max(0.5, float(s["age_h"]))
