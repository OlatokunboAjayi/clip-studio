"""YouTube: OAuth per creator, Shorts upload, and the retention data the learner trains on."""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.readonly",
          "https://www.googleapis.com/auth/yt-analytics.readonly"]


def creds(token_path: Path, client_secrets: Path):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    c = Credentials.from_authorized_user_file(str(token_path), SCOPES) if token_path.exists() else None
    if c and c.expired and c.refresh_token:
        c.refresh(Request())
    if not c or not c.valid:
        c = InstalledAppFlow.from_client_secrets_file(str(client_secrets), SCOPES).run_local_server(port=0)
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(c.to_json(), encoding="utf-8")
    return c


def upload(c, path: Path, title: str, description: str, tags: list[str], privacy: str,
           category: str) -> str:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    yt = build("youtube", "v3", credentials=c)
    body = {"snippet": {"title": title[:100], "description": description, "tags": tags,
                        "categoryId": category},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(path), chunksize=-1, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def metrics(c, video_id: str, published: float) -> dict:
    from googleapiclient.discovery import build

    yta = build("youtubeAnalytics", "v2", credentials=c)
    start = dt.date.fromtimestamp(published).isoformat()
    end = dt.date.today().isoformat()
    base = yta.reports().query(ids="channel==MINE", startDate=start, endDate=end,
                               metrics="views,averageViewPercentage,averageViewDuration,likes,shares,subscribersGained",
                               filters=f"video=={video_id}").execute()
    row = (base.get("rows") or [[0] * 6])[0]
    names = [h["name"] for h in base.get("columnHeaders", [])] or \
        ["views", "averageViewPercentage", "averageViewDuration", "likes", "shares", "subscribersGained"]
    m = dict(zip(names, row))
    try:  # engagedViews is the Shorts-era view count (YouTube changed Shorts counting 2025-03-31)
        ev = yta.reports().query(ids="channel==MINE", startDate=start, endDate=end, metrics="engagedViews",
                                 filters=f"video=={video_id}").execute()
        m["engagedViews"] = (ev.get("rows") or [[None]])[0][0]
    except Exception:
        pass
    try:
        ret = yta.reports().query(ids="channel==MINE", startDate=start, endDate=end,
                                  metrics="audienceWatchRatio,relativeRetentionPerformance",
                                  dimensions="elapsedVideoTimeRatio",
                                  filters=f"video=={video_id}").execute()
        m["curve"] = ret.get("rows") or []  # [[ratio, watchRatio, relativePerf], ...]
    except Exception:
        m["curve"] = []
    return m


def reward(m: dict, creator_median_views: float) -> float:
    """Reward in [0,1]: hook hold (first 15%) + overall relative retention + views vs creator median."""
    views = float(m.get("views") or 0)
    vt = 1 / (1 + math.exp(-math.log((views + 1) / (creator_median_views + 1))))
    curve = m.get("curve") or []
    if curve:
        hook = [r[2] for r in curve if r[0] <= 0.15] or [curve[0][2]]
        hold = sum(hook) / len(hook)
        overall = sum(r[2] for r in curve) / len(curve)
        r = 0.4 * hold + 0.3 * overall + 0.3 * vt
    else:  # small videos often have no curve yet
        r = 0.5 * min(1.0, float(m.get("averageViewPercentage") or 0) / 100) + 0.5 * vt
    return max(0.0, min(1.0, r))


def early(c, video_id: str) -> dict:
    """Cheap early signal from the Data API (Analytics lags 48-72h): current views/likes."""
    from googleapiclient.discovery import build
    r = build("youtube", "v3", credentials=c).videos().list(part="statistics", id=video_id).execute()
    st = (r.get("items") or [{}])[0].get("statistics", {})
    return {"views": float(st.get("viewCount", 0)), "likes": float(st.get("likeCount", 0))}
