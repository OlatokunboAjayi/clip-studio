"""License keys via Gumroad. Three products, set once by the seller before building the pack:

  lifetime   one-time payment  -> unlimited clips forever
  starter    one-time payment  -> STARTER_MONTHLY_CLIPS clips a month
  unlimited  monthly membership -> unlimited clips while the membership is active
                                   (a Starter owner adds this key on top of theirs)

- First activation of a key counts one use; more than MAX_DEVICES computers per key is refused.
- Refunded / charged-back keys and ended memberships stop working at the next re-check.
- Offline: a key verified recently keeps working for GRACE_DAYS.
Leave every product ID empty to ship a build that needs no key (beta testers).
"""
from __future__ import annotations

import hashlib
import json
import platform
import time
import uuid

import requests

from . import product

PRODUCTS = {               # <- paste each Gumroad product ID (Product > Content > License key)
    "lifetime": "",
    "starter": "",
    "unlimited": "",
}
STARTER_MONTHLY_CLIPS = 40
MAX_DEVICES = 3
RECHECK_DAYS, GRACE_DAYS = 3, 10
RANK = {"starter": 1, "unlimited": 2, "lifetime": 3}


def _machine() -> str:
    return hashlib.sha256(f"{uuid.getnode()}|{platform.node()}".encode()).hexdigest()[:16]


def _cache_path():
    return product.data_dir() / "license.json"


def _usage_path():
    return product.data_dir() / "usage.json"


def required() -> bool:
    return any(PRODUCTS.values())


def _verify_one(pid: str, key: str, count_use: bool) -> dict:
    r = requests.post("https://api.gumroad.com/v2/licenses/verify",
                      data={"product_id": pid, "license_key": key.strip(),
                            "increment_uses_count": "true" if count_use else "false"}, timeout=20)
    try:
        j = r.json()
    except ValueError:
        j = {}
    if not j.get("success"):
        return {"ok": False, "why": j.get("message") or "That license key wasn't found."}
    p = j.get("purchase") or {}
    if p.get("refunded") or p.get("chargebacked") or p.get("disputed"):
        return {"ok": False, "why": "This license was refunded."}
    if any(p.get(k) for k in ("subscription_ended_at", "subscription_cancelled_at", "subscription_failed_at")):
        return {"ok": False, "why": "Your Unlimited membership isn't active. Renew it on Gumroad."}
    if count_use and int(j.get("uses", 0)) > MAX_DEVICES:
        return {"ok": False, "why": f"This key is already active on {MAX_DEVICES} computers."}
    return {"ok": True, "email": p.get("email", "")}


def _which(key: str, count_use: bool) -> dict:
    """Try the key against each product; return the tier it belongs to."""
    last = {"ok": False, "why": "That license key wasn't found."}
    for tier, pid in PRODUCTS.items():
        if not pid:
            continue
        res = _verify_one(pid, key, count_use)
        if res["ok"]:
            return {**res, "tier": tier}
        w = res["why"].lower()
        if not any(s in w for s in ("wasn't found", "not found", "does not exist")):
            last = res  # a real problem with a key that exists beats "not found"
    return last


def _load() -> dict:
    try:
        return json.loads(_cache_path().read_text())
    except Exception:
        return {"keys": {}}


def _save(c: dict) -> None:
    _cache_path().write_text(json.dumps(c))


def activate(key: str) -> dict:
    if not required():
        return {"ok": True, "tier": "lifetime"}
    try:
        res = _which(key, count_use=True)
    except requests.RequestException:
        return {"ok": False, "why": "Couldn't reach the license server. Check your internet and try again."}
    if res["ok"]:
        c = _load()
        c["machine"] = _machine()
        c.setdefault("keys", {})[key.strip()] = {"tier": res["tier"], "t": time.time()}
        _save(c)
    return res


def tier() -> str | None:
    """Best active tier on this computer, re-checking keys every few days."""
    if not required():
        return "lifetime"
    c = _load()
    if c.get("machine") != _machine() or not c.get("keys"):
        return None
    best, changed = None, False
    for key, info in list(c["keys"].items()):
        age = (time.time() - info.get("t", 0)) / 86400
        alive = age < RECHECK_DAYS
        if not alive:
            try:
                pid = PRODUCTS.get(info["tier"], "")
                res = _verify_one(pid, key, count_use=False) if pid else {"ok": False}
                if res["ok"]:
                    info["t"], alive, changed = time.time(), True, True
                else:
                    del c["keys"][key]
                    changed = True
            except requests.RequestException:
                alive = age < GRACE_DAYS
        if alive and (best is None or RANK[info["tier"]] > RANK[best]):
            best = info["tier"]
    if changed:
        _save(c)
    return best


def clips_left() -> int | None:
    """None = unlimited. Starter: clips left this calendar month."""
    t = tier()
    if t in ("lifetime", "unlimited"):
        return None
    if t is None:
        return 0
    month = time.strftime("%Y-%m")
    try:
        u = json.loads(_usage_path().read_text())
    except Exception:
        u = {}
    return max(0, STARTER_MONTHLY_CLIPS - int(u.get(month, 0)))


def count_clips(n: int) -> None:
    month = time.strftime("%Y-%m")
    try:
        u = json.loads(_usage_path().read_text())
    except Exception:
        u = {}
    u[month] = int(u.get(month, 0)) + n
    _usage_path().write_text(json.dumps(u))


def status() -> dict:
    if not required():
        return {"ok": True, "tier": "lifetime", "mode": "unlicensed-build", "clips_left": None}
    t = tier()
    if t is None:
        return {"ok": False, "why": "Enter your license key to start.", "tier": None}
    return {"ok": True, "tier": t, "clips_left": clips_left(), "monthly": STARTER_MONTHLY_CLIPS}
