"""Automatic quality gate: nothing broken or off-brand gets posted without a human."""
from __future__ import annotations

import re
import subprocess

from .render import probe


def check(path, cand, cfg: dict) -> list[str]:
    issues = []
    expected = sum(e - s for s, e in cand.segments)
    try:
        info = probe(path)
    except Exception as e:
        return [f"unreadable output: {e}"]
    if abs(info["duration"] - expected) > 1.5:
        issues.append(f"duration {info['duration']:.1f}s != expected {expected:.1f}s")
    if (info["w"], info["h"]) != (cfg["render"]["width"], cfg["render"]["height"]):
        issues.append("wrong resolution")
    out = subprocess.run(["ffmpeg", "-v", "info", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    m = re.search(r"mean_volume:\s*(-?[\d.]+)", out)
    if not m or float(m.group(1)) < -40:
        issues.append("audio silent or missing")
    low = cand.text.lower()
    for w in cfg["guardrails"].get("blocklist", []):
        if re.search(rf"\b{re.escape(w.lower())}\b", low):
            issues.append(f"blocklisted term: {w}")
    if getattr(cand, "open_why", None):
        issues.append("weak opening: " + ", ".join(cand.open_why))
    if info["duration"] < 15:
        issues.append(f"too short to retain ({info['duration']:.0f}s)")
    if not text_safe(cand.text):
        issues.append("slur spoken in clip: needs human review before posting")
    if not standalone_ok(cand):
        issues.append("needs outside context to make sense")
    if not text_safe(cand.hook_text) or not text_safe(getattr(cand, "title", "")):
        issues.append("unsafe on-screen text (slur/profanity)")
    return issues


# Never burn these into a frame or a title, whatever the speaker said.
_HARD = ("nigg", "fagg", "retard", "kike", "chink", "spic", "tranny", "coon")


def text_safe(t: str) -> bool:
    low = re.sub(r"[^a-z]", "", (t or "").lower())
    return not any(w in low for w in _HARD)


def standalone_ok(cand) -> bool:
    """The judge reads a transcript only. Where the clip is carried by sound/visual action
    (little speech, or a strong detected moment) "needs context" says little, so it relaxes."""
    sa = cand.features.get("llm_standalone", 0.5)
    if getattr(cand, "textless", False):
        return True
    floor = 0.15 if cand.features.get("moment", 0.0) >= 0.7 else 0.3
    return sa >= floor
