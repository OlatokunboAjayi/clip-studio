"""Permission ledger: Clip only clips and posts creators who granted rights (or own / public domain).

rights.csv (project root) is the single source of truth. Fail closed: a missing ledger, a revoked or
expired row, or an unparseable expiry all mean "not allowed". Creators in clip.yaml can opt out of the
ledger only with `rights: own` or `rights: public_domain`.
"""
from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

FIELDS = ["creator", "platform", "channel", "scope", "credit", "granted", "expires", "status", "proof"]
OPEN_MODES = {"own", "public_domain"}


def path(cfg: dict) -> Path:
    return Path(cfg["_root"]) / "rights.csv"


def rows(cfg: dict) -> list[dict]:
    p = path(cfg)
    if not p.exists():
        return []
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _active(r: dict, today: dt.date | None = None) -> bool:
    if (r.get("status") or "active").strip().lower() != "active":
        return False
    exp = (r.get("expires") or "").strip()
    if exp:
        try:
            if dt.date.fromisoformat(exp) < (today or dt.date.today()):
                return False
        except ValueError:
            return False  # unparseable expiry fails closed
    return True


def active_rows(cfg: dict, creator: str, today: dt.date | None = None) -> list[dict]:
    return [r for r in rows(cfg) if r.get("creator") == creator and _active(r, today)]


def allowed(cfg: dict, creator_cfg: dict, today: dt.date | None = None) -> bool:
    if creator_cfg.get("rights") in OPEN_MODES:
        return True
    return bool(active_rows(cfg, creator_cfg["name"], today))


def require(cfg: dict, creator_cfg: dict, today: dt.date | None = None) -> None:
    if not allowed(cfg, creator_cfg, today):
        raise PermissionError(
            f"no active rights for creator '{creator_cfg['name']}': add a row with "
            f"`clip rights add` (or set `rights: own` / `public_domain` in clip.yaml)")


def _norm(u: str) -> str:
    u = (u or "").strip().lower().rstrip("/")
    for p in ("https://", "http://", "www."):
        u = u.removeprefix(p)
    return u.removesuffix("/videos").rstrip("/")


def channel_ok(cfg: dict, creator_cfg: dict, chan_url: str, today: dt.date | None = None) -> bool:
    """A watched channel must be listed in the ledger for that creator (open modes skip the check)."""
    if creator_cfg.get("rights") in OPEN_MODES:
        return True
    want = _norm(chan_url)
    for r in active_rows(cfg, creator_cfg["name"], today):
        have = _norm(r.get("channel", ""))
        if have and (want == have or want.startswith(have + "/") or have.startswith(want + "/")):
            return True
    return False


def credit_line(cfg: dict, creator_cfg: dict, today: dt.date | None = None) -> str:
    for r in active_rows(cfg, creator_cfg["name"], today):
        if (r.get("credit") or "").strip():
            return r["credit"].strip()
    return ""


def _write(cfg: dict, data: list[dict]) -> None:
    with path(cfg).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in data:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def add(cfg: dict, **fields) -> dict:
    row = {k: fields.get(k, "") for k in FIELDS}
    row["status"] = row["status"] or "active"
    row["granted"] = row["granted"] or dt.date.today().isoformat()
    if not row["creator"] or not row["proof"]:
        raise ValueError("creator and proof (where the permission is recorded) are required")
    _write(cfg, rows(cfg) + [row])
    return row


def revoke(cfg: dict, creator: str) -> int:
    data = rows(cfg)
    n = 0
    for r in data:
        if r.get("creator") == creator and (r.get("status") or "active").lower() == "active":
            r["status"] = "revoked"
            n += 1
    _write(cfg, data)
    return n
