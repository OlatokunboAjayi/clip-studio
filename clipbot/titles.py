"""Facts-first titles with a faithfulness check and a style bandit (roadmap step 5).

Evidence: LLMs cannot pick winning headlines (barely above random on 17k Upworthy tests), so the model
only has to write TRUE candidates in a few styles; live traffic picks the winner via a Thompson bandit.
Every candidate must pass hard checks:
  - faithful : each capitalised name and number in the title appears in the transcript, the source
               title/description, or the vision description. Accusation words need explicit support.
  - not bait : no "wait for it", "you won't believe", insane/crazy/shocking...
  - safe     : no slur (also protects monetisation); 4-14 words (quotes: 3-12).
"""
from __future__ import annotations

import hashlib
import json
import random
import re

import requests

STYLES = ("who_what", "quote", "question")

SYSTEM = """You write on-screen titles for short clips of real people (IRL streams, vlogs, gameplay).
For EACH clip write up to three candidates, truthful and specific:
- who_what: names who did what, plainly. Examples of the register: "I met Plaqueboymax" |
  "Lacy calls MrBeast asking to help him get 1 Million subs" | "Police kicked us out of the party".
- quote: an exact 3-12 word phrase copied from the transcript that makes sense alone.
- question: a plain question the moment raises, answerable by watching ("Why did the police shut it down?").
Rules: use ONLY facts in the transcript, source info, or visual description. Never invent names, numbers,
motives or accusations. No hashtags, no emojis, no hype words. If the material supports nothing specific,
return empty strings.
Return ONLY JSON: {"clips":[{"id":"...","who_what":"","quote":"","question":""}]}"""

BAIT = re.compile(r"wait for it|you won'?t believe|insane|unbelievable|shocking|crazy|goes wrong|went wrong|"
                  r"nobody saw|what happens next|watch till|stay for", re.I)
ACCUSE = re.compile(r"\b(cheat\w*|stole\w*|steal\w*|arrest\w*|rac(?:ist|ism)|fake\w*|scam\w*|lied|lying|"
                    r"drug\w*|abus\w*|assault\w*|cops?|police)\b", re.I)
_STOP = {"i", "the", "a", "an", "he", "she", "they", "we", "it", "this", "that", "when", "why", "how", "what",
         "who", "my", "his", "her", "their", "our", "and", "but", "so", "then", "if"}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9' ]+", " ", s.lower())


def faithful(title: str, support: str) -> tuple[bool, str]:
    sup = _norm(support)
    toks = re.findall(r"[A-Za-z0-9']+", title)
    words = set(sup.split())
    for t in toks:
        low = t.lower()
        named = t[0].isupper() and low not in _STOP
        if (any(ch.isdigit() for ch in t) or named) and low not in words:
            return False, f"unsupported: {t}"
    m = ACCUSE.search(title)
    if m and m.group(0).lower() not in sup:
        return False, f"accusation not in source: {m.group(0)}"
    return True, ""


def passes(title: str, support: str, style: str) -> tuple[bool, str]:
    from .qa import text_safe
    n = len(title.split())
    lo, hi = (3, 12) if style == "quote" else (4, 14)
    if not (lo <= n <= hi):
        return False, f"length {n}"
    if BAIT.search(title):
        return False, "bait phrase"
    if not text_safe(title):
        return False, "unsafe text"
    if style == "quote" and _norm(title).strip() not in _norm(support):
        return False, "quote not verbatim"
    return faithful(title, support)


class StyleBandit:
    """Beta-Bernoulli Thompson sampling over title styles, per creator, persisted in `models`."""

    def __init__(self, store, creator: str):
        self.store, self.name = store, f"title_styles:{creator}"
        rows = store.q("SELECT data FROM models WHERE name=?", (self.name,))
        self.ab = json.loads(rows[0]["data"]) if rows else {}
        for s in STYLES:
            self.ab.setdefault(s, [1.0, 1.0])

    def choose(self, valid: list[str], rng=random) -> tuple[str, dict]:
        """Returns (style, propensity-by-style estimated by Monte Carlo for off-policy evaluation)."""
        if not valid:
            return "", {}
        wins = {s: 0 for s in valid}
        for _ in range(400):
            wins[max(valid, key=lambda s: rng.betavariate(*self.ab[s]))] += 1
        pick = max(valid, key=lambda s: rng.betavariate(*self.ab[s]))
        return pick, {s: round(w / 400, 3) for s, w in wins.items()}

    def update(self, style: str, reward: float) -> None:
        if style not in self.ab:
            return
        reward = max(0.0, min(1.0, float(reward)))  # Beta parameters must stay > 0
        self.ab[style][0] += reward
        self.ab[style][1] += 1 - reward
        self.store.x("INSERT OR REPLACE INTO models VALUES(?,?)", (self.name, json.dumps(self.ab)))


def candidates(items: dict, source: str, cfg: dict, store, profile: str = "") -> dict:
    """items: id -> {'text','vlm'}; returns id -> {style: title} (raw, unvalidated)."""
    lc = cfg["llm"]
    items = {k: v for k, v in items.items() if len((v["text"] + " " + v.get("vlm", "")).split()) >= 8}
    if not lc.get("enabled") or not items:
        return {}
    head = (f"Creator profile: {profile}\n" if profile else "") + f"Source video: {source or 'n/a'}\n\n"
    body = "\n\n".join(f"### id={k}\nTranscript: {v['text'][:900] or '(little speech)'}\n"
                       f"Visual: {v.get('vlm') or 'n/a'}" for k, v in items.items())
    user = head + body
    key = hashlib.sha256(f"{lc['model']}|{SYSTEM}|{user}".encode()).hexdigest()
    data = store.cache_get(key)
    if data is None:
        try:
            r = requests.post(f"{lc['base_url'].rstrip('/')}/chat/completions",
                              headers={"Authorization": f"Bearer {lc.get('api_key', '')}"},
                              json={"model": lc["model"], "temperature": 0.4,
                                    "response_format": {"type": "json_object"},
                                    "messages": [{"role": "system", "content": SYSTEM},
                                                 {"role": "user", "content": user}]},
                              timeout=lc.get("timeout", 180))
            r.raise_for_status()
            data = json.loads(r.json()["choices"][0]["message"]["content"])
            store.cache_put(key, data)
        except Exception as e:  # noqa: BLE001
            store.log("*", "llm_error", str(e)[:300])
            return {}
    out = {}
    for c in data.get("clips", []):
        k = str(c.get("id"))
        if k in items:
            out[k] = {s: str(c.get(s) or "").strip().strip('"') for s in STYLES}
    return out


def choose(items: dict, source: str, cfg: dict, store, creator: str, profile: str = "") -> dict:
    """Full step-5 pipeline. Returns id -> {'title','style','propensity','variants','rejected'}."""
    raw = candidates(items, source, cfg, store, profile)
    bandit = StyleBandit(store, creator)
    res = {}
    for k, cands in raw.items():
        support = f"{items[k]['text']} {source} {items[k].get('vlm', '')}"
        ok, rej = {}, {}
        for style, t in cands.items():
            if not t:
                continue
            good, why = passes(t, support, style)
            (ok if good else rej)[style] = t if good else f"{t}  [{why}]"
        style, prop = bandit.choose(list(ok))
        if style:
            res[k] = {"title": ok[style], "style": style, "propensity": prop, "variants": ok, "rejected": rej}
    return res
