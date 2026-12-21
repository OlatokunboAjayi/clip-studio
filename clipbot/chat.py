"""Chat-velocity signal from YouTube live-chat replay (roadmap step 6, LIGHTOR-style).

Evidence: chat alone gives 70-90% Precision@K on Dota/LoL streams (not IRL), chat lags the action by
~23-27 s, and raw message count degrades past ~3 highlights per stream, while message length and
dissimilarity help. So: weight by length, down-weight repeated spam, shift earlier by LEAD seconds.
Available only for VODs whose chat replay exists. Twitch/Kick are not wired (no confirmed public VOD
chat endpoint), so this is YouTube-only. Unvalidated on IRL until clip eval says otherwise.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np

LEAD = 25.0
HOP = 0.25


def fetch(video_id: str, dest: Path) -> Path | None:
    """Download the live_chat replay (subtitle track) with yt-dlp; None if the video has none."""
    import yt_dlp
    dest.mkdir(parents=True, exist_ok=True)
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "writesubtitles": True,
            "subtitleslangs": ["live_chat"], "outtmpl": str(dest / "%(id)s.%(ext)s")}
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            y.download([f"https://www.youtube.com/watch?v={video_id}"])
    except Exception:
        return None
    hit = list(dest.glob(f"{video_id}*live_chat*"))
    return hit[0] if hit else None


def parse(path: Path) -> list[tuple[float, str]]:
    """JSON-lines replay -> [(seconds, text)]."""
    out = []
    for line in Path(path).read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            d = json.loads(line)
            ra = d["replayChatItemAction"]
            t = float(ra["videoOffsetTimeMsec"]) / 1000.0
            for a in ra["actions"]:
                r = a.get("addChatItemAction", {}).get("item", {}).get("liveChatTextMessageRenderer")
                if r:
                    out.append((t, "".join(x.get("text", "") for x in r["message"].get("runs", []))))
        except Exception:
            continue
    return out


def curve(msgs: list[tuple[float, str]], total: float, lead: float = LEAD) -> np.ndarray:
    """Per-HOP activity aligned to the ACTION (messages shifted earlier by `lead`), p90-normalised."""
    n = int(total / HOP) + 1
    c = np.zeros(n)
    seen: dict[str, int] = {}
    for t, text in sorted(msgs):
        key = re.sub(r"\W+", "", text.lower())[:24]
        seen[key] = seen.get(key, 0) + 1
        w = min(1.5, 0.5 + len(text) / 40.0) / math.sqrt(seen[key])  # long = informative; spam = repeated
        i = int((t - lead) / HOP)
        if 0 <= i < n:
            c[i] += w
    k = int(4 / HOP)
    sm = np.convolve(c, np.ones(k) / k, mode="same") * k
    base = np.convolve(sm, np.ones(int(60 / HOP)) / int(60 / HOP), mode="same")
    r = np.clip(sm - base, 0, None)
    return r / (np.percentile(r, 90) + 1e-6)
