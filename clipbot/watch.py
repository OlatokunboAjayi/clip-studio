"""Channel watcher: auto-pull each creator's NEW uploads from YouTube, Twitch VODs, TikTok, Kick,
or any of the ~1,800 sites yt-dlp supports. Only creators who gave you rights should be listed.

First sight of a channel only backfills the newest `backfill` videos; everything older is marked
seen, so adding a channel never floods the queue.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from . import rights

SCHEMA = "CREATE TABLE IF NOT EXISTS seen(key TEXT PRIMARY KEY, creator TEXT, url TEXT, title TEXT, ts REAL)"


def normalize(url: str) -> str:
    """Point bare channel URLs at their long-form uploads tab."""
    u = url.rstrip("/")
    if re.search(r"youtube\.com/(@[^/]+|channel/[^/]+|c/[^/]+)$", u):
        return u + "/videos"
    if re.search(r"twitch\.tv/[^/]+$", u):
        return u + "/videos?filter=archives"
    return u


def list_latest(url: str, n: int = 5) -> list[dict]:
    import yt_dlp

    opts = {"quiet": True, "extract_flat": "in_playlist", "playlistend": n, "skip_download": True,
            "ignoreerrors": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(normalize(url), download=False)
    if not info:
        raise RuntimeError(f"channel not reachable or wrong URL: {url}")
    entries = info.get("entries") or [info]
    out = []
    for e in entries[:n]:
        if not e:
            continue
        link = e.get("url") or e.get("webpage_url")
        if link and not link.startswith("http") and e.get("ie_key") == "Youtube":
            link = f"https://www.youtube.com/watch?v={link}"
        out.append({"key": f"{e.get('ie_key') or info.get('extractor_key', '')}:{e.get('id')}",
                    "url": link, "title": e.get("title") or "", "duration": e.get("duration")})
    return out


class Watcher:
    def __init__(self, engine):
        self.e = engine
        self.e.store.db.execute(SCHEMA)
        self.e.store.db.commit()

    def _seen(self, key: str) -> bool:
        return bool(self.e.store.q("SELECT 1 FROM seen WHERE key=?", (key,)))

    def _mark(self, key: str, creator: str, url: str, title: str) -> None:
        self.e.store.x("INSERT OR IGNORE INTO seen VALUES(?,?,?,?,?)", (key, creator, url, title, time.time()))

    def poll(self, creator_cfg: dict, mark: bool = True, backfill_override: int | None = None) -> list[str]:
        """Return new video URLs for this creator."""
        return [it["url"] for it in self.discover(
            creator_cfg, mark=mark, mark_skipped=mark, backfill_override=backfill_override)]

    def discover(self, creator_cfg: dict, mark: bool = True, backfill_override: int | None = None,
                 mark_skipped: bool | None = None) -> list[dict]:
        """Return new video items for this creator.

        `mark` controls marking picked items; `mark_skipped` (defaults to `mark`) controls marking
        skipped/backfill-ignored items and channel registration so failed `make()` calls retry
        without flooding older backlog videos on the next run.
        """
        if mark_skipped is None:
            mark_skipped = mark
        name = creator_cfg["name"]
        min_len = creator_cfg.get("min_source_seconds", 120)
        backfill = backfill_override if backfill_override is not None else creator_cfg.get("backfill", 1)
        new = []
        for chan in creator_cfg.get("watch", []):
            if not rights.channel_ok(self.e.cfg, creator_cfg, chan):
                self.e.store.log(name, "rights_blocked", chan[:300])
                continue
            first_time = backfill_override is not None or not self.e.store.q(
                "SELECT 1 FROM seen WHERE creator=? AND key LIKE ?", (name, f"chan:{chan}%"))
            lookback = max(creator_cfg.get("watch_lookback", 5), backfill)
            try:
                items = list_latest(chan, lookback)
            except Exception as ex:
                self.e.store.log(name, "watch_error", f"{chan}: {ex}"[:300])
                self.e.log(f"[red]watch failed[/] {name} {chan}: {ex}")
                continue
            picked = 0
            for it in items:
                if not it["url"] or (backfill_override is None and self._seen(it["key"])):
                    continue
                too_short = it["duration"] is not None and it["duration"] < min_len
                if too_short or (first_time and picked >= backfill):
                    if mark_skipped:
                        self._mark(it["key"], name, it["url"], it["title"])
                    continue
                picked += 1
                if mark:
                    self._mark(it["key"], name, it["url"], it["title"])
                new.append(dict(it, chan=chan, first_time=first_time))
            if first_time and mark_skipped:
                self._mark(f"chan:{chan}", name, chan, "channel registered")
        return new

    def run(self, creator_cfg: dict, backfill_override: int | None = None) -> int:
        made = 0
        name = creator_cfg["name"]
        for it in self.discover(creator_cfg, mark=False, backfill_override=backfill_override, mark_skipped=True):
            url = it["url"]
            self.e.log(f"[cyan]new upload[/] {name}: {url}")
            try:
                self.e.make(url, name)
                self._mark(it["key"], name, url, it["title"])
                made += 1
            except Exception as ex:
                self.e.store.log(name, "make_error", f"{url}: {ex}"[:300])
                self.e.log(f"[red]failed[/] {url}: {ex}")
        return made


def downloaded_path(dest: Path, info: dict) -> Path:
    for ext in ("mp4", "mkv", "webm"):
        p = dest / f"{info['id']}.{ext}"
        if p.exists():
            return p
    return dest / f"{info['id']}.mp4"
