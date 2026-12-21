"""LLM judge (any OpenAI-compatible endpoint; Ollama by default = free and local).

Token plan: only the NMS shortlist (~12 clips) is sent, in ONE batched call, with a stable
system prefix (cache-friendly) and responses cached by content hash.
"""
from __future__ import annotations

import hashlib
import json

import requests

SYSTEM = """You are an elite short-form editor and attention psychologist (TikTok, YouTube Shorts, Reels).
Score each candidate clip from its transcript. Be harsh; most clips are average.
- hook (0-10): would the first 3 seconds stop a scroll? Curiosity gap, pattern interrupt, stakes, specificity.
- payoff (0-10): does it resolve the loop it opens and end on a punchline, insight or emotional peak?
- standalone (0-10): fully understandable with zero context (no unexplained he/she/it/that).
- title: <=60 chars, curiosity-driven, truthful, no hashtags.
- hook_text: <=7 words shown on screen for the first 3 seconds. It must open a curiosity gap,
  make a bold claim, or name the stakes, using ONLY facts said in the transcript. It teases the
  payoff without giving it away. NEVER a topic label or summary.
    BAD (labels): "Meet Astronaut Jack" | "Spacewalks: Cool but Routine" | "Talking about money"
    GOOD (gaps):  "Spacewalks got BORING for him?" | "He said no to NASA twice" | "The $40k mistake I made"
- title follows the same rule: a reason to watch, not a description.
Return ONLY JSON: {"clips":[{"id":"...","hook":0,"payoff":0,"standalone":0,"title":"...","hook_text":"..."}]}"""


def judge(cands, cfg: dict, store, profile: str = "") -> bool:
    lc = cfg["llm"]
    if not lc.get("enabled") or not cands:
        return False
    items = "\n\n".join(f"### id={c.id} ({c.duration:.0f}s)\n{c.text[:1100]}" for c in cands)
    user = (f"Creator profile: {profile or 'n/a'}\n\n" if profile else "") + f"Candidates:\n\n{items}"
    key = hashlib.sha256(f"{lc['model']}|{SYSTEM}|{user}".encode()).hexdigest()
    data = store.cache_get(key)
    if data is None:
        try:
            r = requests.post(
                f"{lc['base_url'].rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {lc.get('api_key', '')}"},
                json={"model": lc["model"], "temperature": 0.2,
                      "response_format": {"type": "json_object"},
                      "messages": [{"role": "system", "content": SYSTEM},
                                   {"role": "user", "content": user}]},
                timeout=lc.get("timeout", 180))
            r.raise_for_status()
            data = json.loads(r.json()["choices"][0]["message"]["content"])
            store.cache_put(key, data)
        except Exception as e:  # LLM is an enhancer, never a single point of failure
            store.log("*", "llm_error", str(e)[:300])
            return False
    by_id = {str(x.get("id")): x for x in data.get("clips", []) if isinstance(x, dict)}
    for c in cands:
        j = by_id.get(c.id)
        if not j:
            continue
        try:
            c.features["llm_hook"] = min(1.0, max(0.0, float(j.get("hook", 5)) / 10))
            c.features["llm_payoff"] = min(1.0, max(0.0, float(j.get("payoff", 5)) / 10))
            c.features["llm_standalone"] = min(1.0, max(0.0, float(j.get("standalone", 5)) / 10))
        except (TypeError, ValueError):
            continue
        c.title = str(j.get("title") or "")[:90]
        c.hook_text = str(j.get("hook_text") or "")[:60]
    return True


HOOK_SYSTEM = """You write the on-screen hook (<=6 words, shown for 3 seconds) for a short clip of a vlog, stream or game.
You only get a noisy transcript snippet from around the clip's loudest moment. Rules:
- Use ONLY what the snippet supports: a fragment of what was said, a stake, a surprise, or a question it raises.
- Open a curiosity gap. Never summarize or label the topic. No hashtags, no emojis, no invented names or facts.
- If the snippet gives nothing specific to work with, return an empty hook.
Return ONLY JSON: {"hooks":[{"id":"...","hook":"..."}]}"""
_GENERIC = {"this", "that", "what", "when", "wait", "watch", "nobody", "everyone", "happened", "happens",
            "next", "here", "them", "they", "then", "with", "from", "have", "just", "like", "your", "about"}


def _supported(hook: str, snippet: str) -> bool:
    import re
    toks = lambda x: {w for w in re.findall(r"[a-z']{4,}", x.lower()) if w not in _GENERIC}  # noqa: E731
    return bool(toks(hook) & toks(snippet)) and len(hook.split()) <= 8


def moment_hooks(items: dict, cfg: dict, store, profile: str = "") -> dict:
    """items: clip id -> transcript snippet near the peak. Returns id -> hook, only when the snippet backs it."""
    lc = cfg["llm"]
    items = {k: v for k, v in items.items() if len(v.split()) >= 4}
    if not lc.get("enabled") or not items:
        return {}
    user = (f"Creator profile: {profile}\n\n" if profile else "") + "\n\n".join(
        f"### id={k}\n{v[:500]}" for k, v in items.items())
    key = hashlib.sha256(f"{lc['model']}|{HOOK_SYSTEM}|{user}".encode()).hexdigest()
    data = store.cache_get(key)
    if data is None:
        try:
            r = requests.post(f"{lc['base_url'].rstrip('/')}/chat/completions",
                              headers={"Authorization": f"Bearer {lc.get('api_key', '')}"},
                              json={"model": lc["model"], "temperature": 0.3,
                                    "response_format": {"type": "json_object"},
                                    "messages": [{"role": "system", "content": HOOK_SYSTEM},
                                                 {"role": "user", "content": user}]},
                              timeout=lc.get("timeout", 180))
            r.raise_for_status()
            data = json.loads(r.json()["choices"][0]["message"]["content"])
            store.cache_put(key, data)
        except Exception as e:  # noqa: BLE001
            store.log("*", "llm_error", str(e)[:300])
            return {}
    out = {}
    for h in data.get("hooks", []):
        k, txt = str(h.get("id")), str(h.get("hook") or "").strip().strip('"')
        if k in items and txt and _supported(txt, items[k]):
            out[k] = txt[:60]
    return out


CTX_SYSTEM = """You write the on-screen CONTEXT TITLE for a short clip (TikTok / Shorts). It stays on screen the whole clip.
Top clips name WHO and WHAT and the stake, in plain words, so a stranger gets it in one second.
Real examples of the style: "I met Plaqueboymax" | "Lacy calls MrBeast asking to help him get 1 Million subs" |
"Speed collects his 7th Best IRL Streamer Award" | "Police kicked us out of the party".
Rules:
- 5-12 words. A concrete event or claim with a named person/thing when the text gives one. No labels like "Group Photo".
- Use ONLY facts in the source title/transcript. Never invent names, numbers or outcomes.
- Plain sentence case, no hashtags, no emojis, no clickbait words (insane, crazy, unbelievable).
- If the text gives nothing specific, return an empty title.
Return ONLY JSON: {"titles":[{"id":"...","title":"..."}]}"""


def context_titles(items: dict, source: str, cfg: dict, store, profile: str = "") -> dict:
    """items: clip id -> transcript. Returns id -> context title, only when the text backs it."""
    lc = cfg["llm"]
    items = {k: v for k, v in items.items() if len(v.split()) >= 8}
    if not lc.get("enabled") or not items:
        return {}
    head = (f"Creator profile: {profile}\n" if profile else "") + f"Source video: {source or 'n/a'}\n\n"
    user = head + "\n\n".join(f"### id={k}\n{v[:900]}" for k, v in items.items())
    key = hashlib.sha256(f"{lc['model']}|{CTX_SYSTEM}|{user}".encode()).hexdigest()
    data = store.cache_get(key)
    if data is None:
        try:
            r = requests.post(f"{lc['base_url'].rstrip('/')}/chat/completions",
                              headers={"Authorization": f"Bearer {lc.get('api_key', '')}"},
                              json={"model": lc["model"], "temperature": 0.2,
                                    "response_format": {"type": "json_object"},
                                    "messages": [{"role": "system", "content": CTX_SYSTEM},
                                                 {"role": "user", "content": user}]},
                              timeout=lc.get("timeout", 180))
            r.raise_for_status()
            data = json.loads(r.json()["choices"][0]["message"]["content"])
            store.cache_put(key, data)
        except Exception as e:  # noqa: BLE001
            store.log("*", "llm_error", str(e)[:300])
            return {}
    out = {}
    for h in data.get("titles", []):
        k, txt = str(h.get("id")), str(h.get("title") or "").strip().strip('"')
        n = len(txt.split())
        if k in items and 4 <= n <= 14 and _supported_ctx(txt, items[k] + " " + source):
            out[k] = txt[:90]
    return out


def _supported_ctx(title: str, text: str) -> bool:
    import re
    toks = lambda x: {w for w in re.findall(r"[a-z']{4,}", x.lower()) if w not in _GENERIC}  # noqa: E731
    return len(toks(title) & toks(text)) >= 1
