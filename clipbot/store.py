"""SQLite state: sources, clips, learned models, embeddings, LLM cache."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, creator TEXT, path TEXT, created REAL);
CREATE TABLE IF NOT EXISTS clips(
  id TEXT PRIMARY KEY, source_id TEXT, creator TEXT, start REAL, end REAL, path TEXT,
  text TEXT, features TEXT, arm TEXT, policy TEXT, score REAL, title TEXT, hook_text TEXT,
  status TEXT, issues TEXT, platform TEXT, platform_id TEXT, posted_at REAL,
  reward REAL, metrics TEXT, synced_at REAL, created REAL,
  source_ref_id TEXT, reference_url TEXT, attribution TEXT, rights_status TEXT);
CREATE TABLE IF NOT EXISTS scraped_sources(
  id TEXT PRIMARY KEY, url TEXT UNIQUE, platform TEXT, title TEXT, author TEXT,
  channel_url TEXT, published_at TEXT, views REAL, likes REAL, duration REAL,
  thumbnail_url TEXT, rights_status TEXT, attribution TEXT, policy_flags TEXT,
  raw_json TEXT, scraped_at TEXT);
CREATE TABLE IF NOT EXISTS models(name TEXT PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS embeddings(clip_id TEXT PRIMARY KEY, creator TEXT, model TEXT, vec BLOB);
CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS events(ts REAL, creator TEXT, kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS early(clip_id TEXT, age_h REAL, views REAL, likes REAL, ts REAL);
"""

_CLIP_MIGRATE_COLS = ("source_ref_id", "reference_url", "attribution", "rights_status")


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        for col in _CLIP_MIGRATE_COLS:
            try:
                self.db.execute(f"ALTER TABLE clips ADD COLUMN {col} TEXT")
            except sqlite3.OperationalError:
                pass
        self.db.commit()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        if getattr(self, "db", None) is not None:
            self.db.close()
            self.db = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    # generic
    def q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        return self.db.execute(sql, args).fetchall()

    def x(self, sql: str, args: tuple = ()) -> None:
        self.db.execute(sql, args)
        self.db.commit()

    # sources
    def has_source(self, sid: str) -> bool:
        return bool(self.q("SELECT 1 FROM sources WHERE id=?", (sid,)))

    def add_source(self, sid: str, creator: str, path: str) -> None:
        self.x("INSERT OR IGNORE INTO sources VALUES(?,?,?,?)", (sid, creator, path, time.time()))

    # clips
    def save_clip(self, c, path: str, status: str, issues: list[str]) -> None:
        self.x("""INSERT OR REPLACE INTO clips(id,source_id,creator,start,end,path,text,features,arm,
               policy,score,title,hook_text,status,issues,created,
               source_ref_id,reference_url,attribution,rights_status)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (c.id, c.source_id, c.creator, c.start, c.end, path, c.text, json.dumps(c.features),
                c.arm, c.policy, c.score, c.title, c.hook_text, status, json.dumps(issues), time.time(),
                getattr(c, "source_ref_id", None), getattr(c, "reference_url", None),
                getattr(c, "attribution", None), getattr(c, "rights_status", None)))

    def clips(self, where: str = "1=1", args: tuple = ()) -> list[sqlite3.Row]:
        return self.q(f"SELECT * FROM clips WHERE {where} ORDER BY created DESC", args)

    # models
    def get_model(self, name: str):
        r = self.q("SELECT data FROM models WHERE name=?", (name,))
        return json.loads(r[0]["data"]) if r else None

    def put_model(self, name: str, data) -> None:
        self.x("INSERT OR REPLACE INTO models VALUES(?,?)", (name, json.dumps(data)))

    # embeddings
    def put_vec(self, clip_id: str, creator: str, model: str, v: np.ndarray) -> None:
        self.x("INSERT OR REPLACE INTO embeddings VALUES(?,?,?,?)",
               (clip_id, creator, model, v.astype(np.float32).tobytes()))

    def rewarded_vecs(self, model: str, creator: str | None = None):
        sql = """SELECT e.vec, c.reward FROM embeddings e JOIN clips c ON c.id=e.clip_id
                 WHERE c.reward IS NOT NULL AND e.model=?"""
        args: tuple = (model,)
        if creator:
            sql += " AND e.creator=?"
            args += (creator,)
        rows = self.q(sql, args)
        if not rows:
            return None, None
        return (np.stack([np.frombuffer(r["vec"], dtype=np.float32) for r in rows]),
                np.array([r["reward"] for r in rows], dtype=np.float32))

    # cache + log
    def cache_get(self, key: str):
        r = self.q("SELECT value FROM cache WHERE key=?", (key,))
        return json.loads(r[0]["value"]) if r else None

    def cache_put(self, key: str, value) -> None:
        self.x("INSERT OR REPLACE INTO cache VALUES(?,?)", (key, json.dumps(value)))

    def log(self, creator: str, kind: str, detail: str = "") -> None:
        self.x("INSERT INTO events VALUES(?,?,?,?)", (time.time(), creator, kind, detail))
