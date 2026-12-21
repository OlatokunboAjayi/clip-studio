"""Attention psychology -> numeric features.

Each feature maps to a documented mechanism:
  curiosity / open_loop   Loewenstein's information-gap theory: a question the viewer needs closed.
  contrarian / hook_energy Pattern interrupt: break the feed's predicted rhythm (claim or audio spike).
  specificity             Concrete numbers read as credible and "worth knowing".
  emotion / humor         High-arousal content is shared more (Berger & Milkman, 2012).
  story                   Narrative transport holds attention past the hook.
  cold_open / dangling    Starting mid-thought ("and he...") loses viewers with no context.
  pacing / dead_air       Retention collapses on silence; ~2.5-3.5 words/sec feels "fast but clear".
  clean_ending            Ending on a completed beat lets the payoff land (and loops cleanly).
The weights below are only a PRIOR; the learner rewrites them from real retention data.
"""
from __future__ import annotations

import math
import re

from .models import Candidate

FILLERS = {"um", "uh", "like", "so", "yeah", "okay", "ok", "right", "basically", "literally",
           "anyway", "well", "mm"}
CONNECTORS = {"and", "but", "because", "or", "then", "which", "also", "plus"}
DANGLING = {"he", "she", "they", "it", "that", "this", "those", "these", "him", "her", "them"}

CURIOSITY = [
    r"\bhere'?s (why|how|what|the thing)\b", r"\bthe (reason|secret|truth|problem|crazy part|craziest thing)\b",
    r"\b(nobody|no one) (tells|talks|knows|told)\b", r"\bwhat (happened|nobody|most people)\b",
    r"\byou won'?t believe\b", r"\bi (never|didn'?t) (told|tell|realize|know)\b", r"\bturns out\b",
    r"\bguess what\b", r"\bwait (till|until)\b", r"\bthe one thing\b", r"\bfound out\b",
    r"\bsecret\b", r"\bthe (first|last) time\b", r"\bwhy (you|i|we|people)\b",
]
CONTRARIAN = [
    r"\b(actually|wrong|myth|lie|lying|overrated|underrated|stop|quit|worst|biggest mistake)\b",
    r"\beveryone (thinks|says|believes)\b", r"\bmost people\b", r"\bunpopular opinion\b",
    r"\bhot take\b", r"\bnever (do|again|ever)\b",
]
STORY = [
    r"\b(so i|one time|when i was|i remember|last (week|year|night|summer))\b",
    r"\bmy (dad|mom|brother|sister|friend|boss|girl|man)\b", r"\bthis (guy|girl|dude|lady)\b",
]
EMOTION = {"crazy", "insane", "scared", "terrified", "died", "dead", "fired", "broke", "million",
           "millions", "cried", "crying", "fight", "angry", "hate", "love", "shocked", "wild",
           "unbelievable", "embarrassing", "worst", "best", "rich", "money", "cheated", "lost",
           "won", "danger", "risk", "fear", "panic", "jail", "caught", "screaming", "bro"}
LAUGH = re.compile(r"(\bha(ha)+\b|\blol\b|\blmao\b|\[laugh\w*\]|\(laugh\w*\))", re.I)
NUM = re.compile(r"(\$\s?\d|\d+\s?%|\b\d[\d,.]*\b|\b(hundred|thousand|million|billion)\b)", re.I)


def _tok(t: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", t.lower())


def _hits(patterns: list[str], text: str) -> int:
    return sum(1 for p in patterns if re.search(p, text, re.I))


def _sig(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-z))


def features(c: Candidate, audio=None, cuts: list[float] = ()) -> dict:
    words = c.words
    first = c.sentences[0].text
    hook = " ".join(w.text for w in words if w.start - c.start <= 3.0) or first
    ht, all_t = _tok(hook), _tok(c.text)
    f: dict[str, float] = {}

    f["curiosity"] = min(1.0, _hits(CURIOSITY, f"{hook} {first}") / 2)
    f["question_hook"] = 1.0 if "?" in first else 0.0
    f["contrarian"] = min(1.0, _hits(CONTRARIAN, first) / 2)
    f["story"] = min(1.0, float(_hits(STORY, first)))
    f["specificity"] = min(1.0, len(NUM.findall(first)) / 2)
    f["emotion"] = min(1.0, sum(t in EMOTION for t in all_t) / max(3.0, len(all_t) / 25))
    f["direct_address"] = min(1.0, sum(t in ("you", "your", "you're", "yourself") for t in ht) / 2)
    f["humor"] = min(1.0, len(LAUGH.findall(c.text)) / 2)
    f["open_loop"] = 1.0 if (f["curiosity"] or f["question_hook"]) and len(c.sentences) >= 3 else 0.0

    first_tok = ht[0] if ht else ""
    f["cold_open"] = 1.0 if first_tok in CONNECTORS else 0.0
    f["filler_start"] = 1.0 if first_tok in FILLERS else 0.0
    f["dangling_ref"] = 1.0 if any(t in DANGLING for t in ht[:2]) else 0.0

    gaps = [b.start - a.end for a, b in zip(words, words[1:])]
    f["dead_air"] = min(1.0, max(0.0, (max(gaps, default=0.0) - 0.8) / 1.5))
    wps = len(words) / max(1.0, c.duration)
    f["pacing"] = math.exp(-(((wps - 2.9) / 0.9) ** 2))
    last_toks = _tok(c.sentences[-1].text)
    f["clean_ending"] = 1.0 if c.sentences[-1].text.rstrip().endswith((".", "!", "?")) and \
        (last_toks[-1:] or [""])[0] not in CONNECTORS | {"so"} else 0.0
    f["length_fit"] = math.exp(-(((c.duration - 46) / 17) ** 2))

    if audio is not None:
        f["energy"] = _sig(audio.z(c.start, c.end))
        f["hook_energy"] = _sig(audio.peak_z(c.start, c.start + 3) - audio.z(c.start - 5, c.start))
        f["end_energy"] = _sig(audio.peak_z(c.end - 4, c.end))
    else:
        f["energy"] = f["hook_energy"] = f["end_energy"] = 0.5
    f["visual_interrupt"] = min(1.0, sum(1 for t in cuts if c.start <= t <= c.start + 3) / 2)
    f["asr_confidence"] = sum(w.prob for w in words) / max(1, len(words))

    # Filled by the LLM judge on the shortlist; neutral until then.
    for k in ("llm_hook", "llm_payoff", "llm_standalone"):
        f[k] = c.features.get(k, 0.5)
    f["teaser"] = c.features.get("teaser", 0.0)
    return f


ARMS = ["curiosity", "question", "contrarian", "story", "number", "emotion", "statement"]


def classify_arm(f: dict) -> str:
    ranked = [("curiosity", f["curiosity"]), ("question", f["question_hook"]),
              ("contrarian", f["contrarian"]), ("story", f["story"]),
              ("number", f["specificity"]), ("emotion", f["emotion"])]
    name, v = max(ranked, key=lambda x: x[1])
    return name if v > 0 else "statement"


def hook_strength(f: dict) -> float:
    return (f["curiosity"] + f["question_hook"] + f["contrarian"] + f["specificity"]
            + f["hook_energy"] - f["cold_open"] - f["dangling_ref"] - f["filler_start"])


PRIOR_WEIGHTS: dict[str, float] = {
    "curiosity": 1.2, "question_hook": 0.6, "contrarian": 0.9, "story": 0.6, "specificity": 0.5,
    "emotion": 0.8, "direct_address": 0.4, "humor": 0.9, "open_loop": 1.0,
    "cold_open": -1.2, "filler_start": -0.8, "dangling_ref": -1.0, "dead_air": -1.0,
    "pacing": 0.6, "clean_ending": 0.8, "length_fit": 0.5,
    "energy": 0.4, "hook_energy": 0.8, "end_energy": 0.4, "visual_interrupt": 0.3,
    "asr_confidence": 0.3, "llm_hook": 1.4, "llm_payoff": 1.1, "llm_standalone": 0.9, "teaser": 0.2,
}
FEATURE_ORDER = list(PRIOR_WEIGHTS)
