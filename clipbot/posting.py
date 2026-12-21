"""Posting through Upload-Post (https://upload-post.com): one API key, the buyer's own socials.

The buyer signs up, connects TikTok / Instagram / YouTube / X / Facebook / Threads to a profile
there, and pastes the API key + profile name into Clip Studio. Quotas and auth stay theirs.
"""
from __future__ import annotations

from pathlib import Path

import requests

API = "https://api.upload-post.com/api"
PLATFORMS = ["tiktok", "instagram", "youtube", "x", "facebook", "threads", "linkedin", "pinterest"]


class PostError(Exception):
    pass


def _h(key: str) -> dict:
    return {"Authorization": f"Apikey {key}"}


def check(key: str) -> dict:
    """Validate a key and list the profiles (and their connected socials) on the account."""
    if not key:
        raise PostError("No Upload-Post API key yet. Paste it in Settings.")
    r = requests.get(f"{API}/uploadposts/users", headers=_h(key), timeout=30)
    if r.status_code in (401, 403):
        raise PostError("Upload-Post rejected that API key.")
    profiles = []
    if r.ok:
        data = r.json()
        for p in data.get("profiles", data.get("users", [])) or []:
            accts = p.get("social_accounts") or {}
            profiles.append({"name": p.get("username") or p.get("user"),
                             "connected": sorted(k for k, v in accts.items() if v)})
        return {"ok": True, "profiles": profiles}
    me = requests.get(f"{API}/uploadposts/me", headers=_h(key), timeout=30)  # key check fallback
    if me.status_code in (401, 403):
        raise PostError("Upload-Post rejected that API key.")
    me.raise_for_status()
    return {"ok": True, "profiles": []}


def status(key: str, request_id: str) -> dict:
    r = requests.get(f"{API}/uploadposts/status", headers=_h(key), params={"request_id": request_id}, timeout=30)
    r.raise_for_status()
    return r.json()


def post(key: str, user: str, video: Path, title: str, platforms: list[str],
         description: str = "", schedule_iso: str | None = None) -> dict:
    if not key or not user:
        raise PostError("Connect posting first: Settings → Upload-Post key and profile name.")
    plats = [p for p in platforms if p in PLATFORMS]
    if not plats:
        raise PostError("Pick at least one platform.")
    data = [("user", user), ("title", title[:2200]), ("async_upload", "true")]
    data += [("platform[]", p) for p in plats]
    if description:
        data.append(("description", description[:5000]))
    if "youtube" in plats:
        data += [("youtube_title", title[:100]), ("privacyStatus", "public")]
    if schedule_iso:
        data.append(("scheduled_date", schedule_iso))
    with open(video, "rb") as f:
        r = requests.post(f"{API}/upload", headers=_h(key), data=data,
                          files={"video": (Path(video).name, f, "video/mp4")}, timeout=600)
    try:
        body = r.json()
    except ValueError:
        body = {"message": r.text[:300]}
    if r.status_code >= 400 or body.get("success") is False:
        raise PostError(body.get("message") or body.get("error") or f"HTTP {r.status_code}")
    return body
