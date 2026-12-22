"""Posting through Upload-Post (https://upload-post.com): one API key, the buyer's own socials.

The buyer signs up, connects TikTok / Instagram / YouTube / X / Facebook / Threads to a profile
there, and pastes the API key + profile name into Clip Studio. Quotas and auth stay theirs.
"""
from __future__ import annotations

import uuid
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
                             "connected": sorted(k for k, v in accts.items() if v),  # "" / null = not connected
                             "reconnect": sorted(k for k, v in accts.items()
                                                 if isinstance(v, dict) and v.get("reauth_required"))})
        plan = data.get("plan") or ""
        return {"ok": True, "profiles": profiles, "plan": "Free" if plan in ("", "default") else plan,
                "free": plan in ("", "default")}
    me = requests.get(f"{API}/uploadposts/me", headers=_h(key), timeout=30)  # key check fallback
    if me.status_code in (401, 403):
        raise PostError("Upload-Post rejected that API key.")
    me.raise_for_status()
    return {"ok": True, "profiles": []}


def status(key: str, request_id: str = "", job_id: str = "") -> dict:
    """Upload-Post status. 'completed' only means every platform finished: read results[] per platform."""
    params = {"job_id": job_id} if job_id else {"request_id": request_id}
    r = requests.get(f"{API}/uploadposts/status", headers=_h(key), params=params, timeout=30)
    if r.status_code == 404:
        return {"status": "not_found"}
    r.raise_for_status()
    return r.json()


def summarize(body: dict) -> str:
    """One line for the user from an upload/status response, including TikTok's silent draft fallback."""
    res = body.get("results") or {}
    items = res.items() if isinstance(res, dict) else ((r.get("platform", "?"), r) for r in res)
    good, bad, drafts = [], [], []
    for plat, r in items:
        r = r or {}
        if r.get("fallback_to_inbox"):
            drafts.append(plat)
        elif r.get("success") is False:
            bad.append(f"{plat} ({(r.get('error') or r.get('message') or 'failed')[:80]})")
        elif r.get("success"):
            good.append(plat)
    out = []
    if good:
        out.append("Posted to " + ", ".join(good))
    if drafts:
        out.append("TikTok saved it to your drafts instead of posting (daily limit). Open TikTok to publish it")
    if bad:
        out.append("Failed: " + "; ".join(bad))
    return ". ".join(out)


def post(key: str, user: str, video: Path, title: str, platforms: list[str],
         description: str = "", schedule_iso: str | None = None) -> dict:
    if not key or not user:
        raise PostError("Connect posting first: Settings → Upload-Post key and profile name.")
    plats = [p for p in platforms if p in PLATFORMS]
    if not plats:
        raise PostError("Pick at least one platform.")
    rid = uuid.uuid4().hex  # same id on a retry -> Upload-Post won't post twice
    data = [("user", user), ("title", title[:2200]), ("async_upload", "true"), ("request_id", rid)]
    data += [("platform[]", p) for p in plats]
    if description:
        data.append(("description", description[:5000]))
    if "youtube" in plats:
        data += [("youtube_title", title[:100]), ("privacyStatus", "public")]
    if schedule_iso:
        data.append(("scheduled_date", schedule_iso))
    if "tiktok" in plats:
        data.append(("tiktok_title", title[:2200]))
    hdr = _h(key) | {"Idempotency-Key": rid, "X-Request-Id": rid}
    r = None
    for attempt in range(2):  # one retry on a dropped connection; the idempotency key prevents a double post
        try:
            with open(video, "rb") as f:
                r = requests.post(f"{API}/upload", headers=hdr, data=data,
                                  files={"video": (Path(video).name, f, "video/mp4")}, timeout=600)
            break
        except requests.ConnectionError as e:
            if attempt:
                raise PostError("Couldn't reach Upload-Post. Check your internet and try again.") from e
    try:
        body = r.json()
    except ValueError:
        body = {"message": r.text[:300]}
    if r.status_code == 429:
        raise PostError("Upload-Post says you've hit your plan's limit (the free plan is 10 posts a month). "
                        "Upgrade on upload-post.com or try again later.")
    if r.status_code in (401, 403):
        raise PostError("Upload-Post rejected your API key. Check it in Settings.")
    if r.status_code >= 400 or body.get("success") is False:
        raise PostError(body.get("message") or body.get("error") or f"Upload-Post error {r.status_code}")
    body.setdefault("request_id", rid)
    body["summary"] = summarize(body)
    return body
