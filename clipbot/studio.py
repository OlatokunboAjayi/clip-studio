"""Clip Studio: the buyer-facing local web app (stdlib server, opens in their browser).

Upload a video (or paste a link) -> clips are found, cut to 9:16 with captions -> pick music / meme
SFX -> download or post to the platforms they connected. One job runs at a time in the background.
"""
from __future__ import annotations

import json
import mimetypes
import os
import queue
import re
import secrets
import socket
import threading
import time
import traceback
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import license as lic
from . import posting, product, sound, updates

D = product.data_dir()
STARTER = D / "sfx_starter"
JOBS_F, CLIPS_F = D / "jobs.json", D / "clips.json"
LOCK = threading.RLock()
Q: "queue.Queue[str]" = queue.Queue()
MARKUP = re.compile(r"\[/?[a-z ]+\]")
SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]+")


# ---------------- tiny JSON store ----------------
def _load(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(p: Path, d: dict) -> None:
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(p)


def jobs() -> dict:
    with LOCK:
        return _load(JOBS_F)


def clips() -> dict:
    with LOCK:
        return _load(CLIPS_F)


def update(p: Path, key: str, **kw) -> dict:
    with LOCK:
        d = _load(p)
        d.setdefault(key, {}).update(kw)
        _save(p, d)
        return d[key]


# ---------------- clip finishing ----------------
def finish(cid: str, music: str | None = None, volume: float | None = None, sfx: bool | None = None,
           music_start: float | None = None, sound_only: bool | None = None) -> dict:
    """(Re)build the final file: raw render + any sound (bed or replacement) + meme SFX."""
    s = product.load_settings()
    c = clips()[cid]
    music = s["music_track"] if music is None else music
    volume = s["music_volume"] if volume is None else volume
    sfx = s["sfx"] if sfx is None else sfx
    music_start = float(c.get("music_start", 0) if music_start is None else music_start)
    sound_only = bool(s.get("sound_only") if sound_only is None else sound_only)
    mpath = (D / "music" / music) if music else None
    if mpath and not mpath.exists():
        mpath = None
    effects = []
    if sfx:
        lib = {p.name: p for p in list(STARTER.glob("*.wav")) + [q for q in (D / "sfx").iterdir()
                                                                if q.suffix.lower() in sound.AUDIO_EXT]}
        hook = c.get("sfx_hook") or ("boom.wav" if "boom.wav" in lib else next(iter(lib), None))
        peak_fx = c.get("sfx_peak") or ("ding.wav" if "ding.wav" in lib else hook)
        if hook in lib:
            effects.append((0.05, lib[hook]))
        t = sound.loudest_moment(Path(c["raw"]))
        if t and peak_fx in lib:
            effects.append((max(0.0, t - 0.15), lib[peak_fx]))
    out = D / "out" / f"{cid}.mp4"
    sound.mix(Path(c["raw"]), out, mpath, volume, effects, music_start, sound_only)
    return update(CLIPS_F, cid, final=str(out), music=music or "", music_volume=volume, sfx=bool(sfx),
                  music_start=music_start, sound_only=bool(sound_only and mpath), v=int(time.time()))


def do_post(cid: str, platforms: list[str], schedule: str | None = None) -> dict:
    s = product.load_settings()
    c = clips()[cid]
    res = posting.post(s["uploadpost_key"], s["uploadpost_user"], Path(c["final"]), c["title"],
                       platforms, c.get("description", ""), schedule)
    hist = c.get("posts", []) + [{"t": time.strftime("%Y-%m-%d %H:%M"), "platforms": platforms,
                                  "schedule": schedule or "", "request_id": res.get("request_id", ""),
                                  "job_id": res.get("job_id", ""), "summary": res.get("summary", ""),
                                  "results": res.get("results", {})}]
    return update(CLIPS_F, cid, posts=hist, status="posted" if not schedule else "scheduled")


# ---------------- background worker ----------------
def run_job(jid: str) -> None:
    from .pipeline import Engine
    j = jobs()[jid]
    log_lines: list[str] = []

    def log(msg) -> None:
        line = MARKUP.sub("", str(msg)).strip()
        if line:
            log_lines.append(line)
            stage = j.get("stage")
            low = line.lower()
            if low.startswith("source"): stage = "Listening (the first video also downloads the speech model)"
            elif "transcribed" in low: stage = "Finding the best moments"
            elif "shortlist" in low: stage = "Ranking the moments"
            elif "vision" in low: stage = "Checking the openings"
            elif low.startswith("cutting"): stage = "Cutting and captioning " + line.split(" ", 1)[1]
            update(JOBS_F, jid, log=log_lines[-40:], stage=stage)

    try:
        update(JOBS_F, jid, status="running",
               stage="Downloading the video" if j["source"].startswith("http") else "Getting the video ready")
        s = product.load_settings()
        left = lic.clips_left()
        if left == 0:
            raise RuntimeError(f"You've used this month's {lic.STARTER_MONTHLY_CLIPS} clips. "
                               "Add an Unlimited key in Settings to keep going.")
        if left is not None:
            s = dict(s, clips_per_video=min(int(s["clips_per_video"]), left))
        eng = Engine(product.engine_config(s), log=log)
        rows = eng.make(j["source"], "me")
        made = []
        for r in rows:
            if r["status"] != "ready":
                continue
            cid = r["id"]
            title = (r.get("title") or "").strip() or f"Clip {len(made) + 1} from {Path(j['name']).stem}"[:100]
            update(CLIPS_F, cid, id=cid, job=jid, title=title, raw=r["path"], dur=round(r["dur"], 1),
                   score=round(r["score"], 3), status="ready", created=time.strftime("%Y-%m-%d %H:%M"),
                   source=j["name"])
            update(JOBS_F, jid, stage=f"Adding sound ({len(made) + 1} of {len(rows)})")
            finish(cid)
            made.append(cid)
            if s.get("auto_post") and s.get("uploadpost_key"):
                try:
                    do_post(cid, s.get("platforms") or ["youtube"])
                except Exception as e:  # noqa: BLE001
                    log(f"auto-post failed: {e}")
        if made:
            lic.count_clips(len(made))
        update(JOBS_F, jid, status="done", stage=(f"{len(made)} clips ready" if made else "No clips found. Try a longer video with more talking."), clips=made,
               finished=time.strftime("%H:%M"))
    except Exception as e:  # noqa: BLE001
        msg = str(e) or e.__class__.__name__
        if "no active rights" in msg:
            msg = "Confirm you own or have permission to clip this video."
        update(JOBS_F, jid, status="failed", stage=msg[:300], trace=traceback.format_exc()[-2000:])


def worker() -> None:
    while True:
        jid = Q.get()
        try:
            if jobs().get(jid, {}).get("status") == "queued":  # removed or already handled -> skip
                run_job(jid)
        finally:
            Q.task_done()


def new_job(source: str, name: str) -> str:
    jid = time.strftime("%m%d%H%M%S") + secrets.token_hex(2)
    update(JOBS_F, jid, id=jid, source=source, name=name, status="queued", stage="Waiting in line",
           created=time.strftime("%Y-%m-%d %H:%M"))
    Q.put(jid)
    return jid


# ---------------- HTTP ----------------
UI = Path(__file__).with_name("ui.html")
FONTS = product.ASSETS / "fonts"


class H(BaseHTTPRequestHandler):
    server_version = "ClipStudio"

    def log_message(self, *a) -> None:  # quiet console
        pass

    def _json(self, obj, code: int = 200) -> None:
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _err(self, msg: str, code: int = 400) -> None:
        self._json({"error": msg}, code)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _file(self, p: Path, download: str | None = None) -> None:
        if not p.is_file():
            return self._err("not found", 404)
        size = p.stat().st_size
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        m = re.match(r"^bytes=(\d*)-(\d*)$", (rng or "").strip())
        if m and (m.group(1) or m.group(2)) and size:
            a, b = m.groups()
            if a:
                start, end = int(a), min(int(b), size - 1) if b else size - 1
            else:
                start = max(0, size - int(b))
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (ConnectionResetError, BrokenPipeError):
                pass

    def _upload_to(self, folder: Path, name: str) -> Path:
        name = SAFE_NAME.sub("_", Path(name).name)[-120:] or "file"
        dest = folder / name
        if dest.exists():
            dest = folder / f"{dest.stem}_{secrets.token_hex(2)}{dest.suffix}"
        left = int(self.headers.get("Content-Length") or 0)
        with open(dest, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        return dest

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        if host in ("127.0.0.1", "localhost"):
            return True
        self._err("forbidden", 403)
        return False

    def _guard(self) -> bool:
        """Only this machine's browser may call the API (blocks other sites and DNS rebinding)."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        if host not in ("127.0.0.1", "localhost"):
            self._err("forbidden", 403)
            return False
        origin = self.headers.get("Origin") or ""
        if origin and not re.match(r"https?://(127\.0\.0\.1|localhost)(:\d+)?$", origin):
            self._err("forbidden", 403)
            return False
        if lic.required() and self.path.split("?")[0] not in ("/api/license", "/api/state") \
                and not lic.status()["ok"]:
            self._err("license", 402)
            return False
        return True

    def do_GET(self) -> None:  # noqa: N802
        u = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(u.query)
        if u.path.startswith("/fonts/"):
            f = FONTS / Path(u.path).name
            return self._file(f) if f.suffix in (".ttf", ".woff2") else self._err("not found", 404)
        if not self._host_ok():
            return
        if u.path == "/notices":
            body = (Path(__file__).with_name("THIRD_PARTY_NOTICES.txt")).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path == "/":
            b = UI.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if u.path == "/api/state":
            s = product.load_settings()
            return self._json({"settings": product.public_settings(s), "license": lic.status(),
                               "jobs": sorted(jobs().values(), key=lambda x: x.get("created", ""), reverse=True)[:30],
                               "clips": sorted(clips().values(), key=lambda x: x.get("created", ""), reverse=True),
                               "library": sound.library(D / "music", D / "sfx", STARTER),
                               "platforms": posting.PLATFORMS, "version": product.VERSION,
                               "posting_ready": bool(s["uploadpost_key"] and s["uploadpost_user"]),
                               "data_dir": str(D)})
        if not self._guard():
            return
        m = re.match(r"^/(media|download)/(\w+)$", u.path)
        if m:
            c = clips().get(m.group(2))
            if not c:
                return self._err("not found", 404)
            fn = SAFE_NAME.sub("", c["title"])[:60].strip() or c["id"]
            return self._file(Path(c.get("final") or c["raw"]), f"{fn}.mp4" if m.group(1) == "download" else None)
        if u.path == "/api/update":
            return self._json(updates.check(force=bool(qs.get("force"))) | {"command": updates.command(),
                                                                             "one_click": os.name == "nt"})
        if u.path == "/api/support":
            return self._json({"text": updates.support_info(jobs())})
        if u.path == "/api/sounds/search":
            q = (qs.get("q") or [""])[0].strip()
            if not q:
                return self._json({"presets": sound.SOUND_PRESETS, "results": []})
            try:
                return self._json({"presets": sound.SOUND_PRESETS, "results": sound.search_sounds(q)})
            except Exception as e:  # noqa: BLE001
                return self._err("Sound search failed: " + str(e)[:120])
        if u.path == "/audio":
            name = Path((qs.get("name") or [""])[0]).name
            for folder in (D / "music", D / "sfx", STARTER):
                if (folder / name).exists():
                    return self._file(folder / name)
            return self._err("not found", 404)
        self._err("not found", 404)

    def do_PUT(self) -> None:  # noqa: N802  raw-body uploads (no multipart parsing needed)
        if not self._guard():
            return
        u = urllib.parse.urlparse(self.path)
        name = urllib.parse.parse_qs(u.query).get("name", ["upload.mp4"])[0]
        if u.path == "/api/upload":
            p = self._upload_to(D / "uploads", name)
            return self._json({"job": new_job(str(p), p.name)})
        if u.path in ("/api/music", "/api/sfx"):
            ext = Path(name).suffix.lower()
            vid = ext in {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
            if ext not in sound.AUDIO_EXT and not vid:
                return self._err("Use an audio or video file (mp3, wav, m4a, mp4, mov…).")
            folder = D / u.path.rsplit("/", 1)[1]
            p = self._upload_to(folder, name)
            if vid:  # take the sound out of a video
                import subprocess
                a = p.with_suffix(".m4a")
                r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(p), "-vn", "-c:a", "aac",
                                    "-b:a", "192k", str(a)], capture_output=True)
                p.unlink(missing_ok=True)
                if r.returncode != 0 or not a.exists():
                    return self._err("That video has no sound we could read.")
                p = a
            return self._json({"name": p.name})
        self._err("not found", 404)

    def do_POST(self) -> None:  # noqa: N802
        if not self._guard():
            return
        u = urllib.parse.urlparse(self.path)
        try:
            b = self._body()
        except ValueError:
            return self._err("bad json")
        try:
            if u.path == "/api/update/start":
                if not updates.start_update():
                    return self._err("Paste the update command into Terminal.")
                return self._json({"ok": True})
            if u.path == "/api/license":
                return self._json(lic.activate(b.get("key", "")))
            if u.path == "/api/url":
                url = (b.get("url") or "").strip()
                if not re.match(r"https?://", url):
                    return self._err("Paste a full link that starts with https://")
                return self._json({"job": new_job(url, url)})
            if u.path == "/api/settings":
                return self._json(product.public_settings(product.save_settings(b)))
            if u.path == "/api/music/link":  # any sound from a link -> the music library
                url = (b.get("url") or "").strip()
                if not re.match(r"https?://", url):
                    return self._err("Paste a full link that starts with https://")
                try:
                    p = sound.grab_audio(url, D / "music")
                except Exception as e:  # noqa: BLE001
                    return self._err("Couldn't get the sound from that link. " + str(e).split("\n")[0][:160])
                return self._json({"name": p.name})
            if u.path == "/api/posting/check":
                return self._json(posting.check(product.load_settings()["uploadpost_key"]))
            m = re.match(r"^/api/clip/(\w+)/poststatus$", u.path)
            if m:
                c = clips().get(m.group(1))
                if not c or not c.get("posts"):
                    return self._err("This clip hasn't been posted yet.", 404)
                last = c["posts"][-1]
                st = posting.status(product.load_settings()["uploadpost_key"], last.get("request_id", ""),
                                    last.get("job_id", ""))
                state = st.get("status", "")
                last["summary"] = posting.summarize(st) or {
                    "completed": "Done", "failed": "Upload-Post couldn't post it", "not_found": "Upload-Post has no record of this post",
                }.get(state, "Still posting… check again in a minute")
                last["state"] = state
                return self._json(update(CLIPS_F, c["id"], posts=c["posts"]))
            m = re.match(r"^/api/clip/(\w+)/(remix|title|post|delete)$", u.path)
            if m:
                cid, act = m.groups()
                if cid not in clips():
                    return self._err("clip not found", 404)
                if act == "remix":
                    update(CLIPS_F, cid, sfx_hook=b.get("sfx_hook") or "", sfx_peak=b.get("sfx_peak") or "")
                    return self._json(finish(cid, b.get("music", ""), float(b.get("music_volume", 18)),
                                             bool(b.get("sfx", True)), float(b.get("music_start") or 0),
                                             bool(b.get("sound_only", False))))
                if act == "title":
                    return self._json(update(CLIPS_F, cid, title=(b.get("title") or "")[:200],
                                             description=(b.get("description") or "")[:2000]))
                if act == "post":
                    return self._json(do_post(cid, b.get("platforms") or [], b.get("schedule") or None))
                if act == "delete":
                    with LOCK:
                        d = _load(CLIPS_F)
                        c = d.pop(cid)
                        _save(CLIPS_F, d)
                    for k in ("final", "raw"):
                        if c.get(k):
                            Path(c[k]).unlink(missing_ok=True)
                    return self._json({"ok": True})
            m = re.match(r"^/api/job/(\w+)/(retry|remove)$", u.path)
            if m:
                jid, act = m.groups()
                j = jobs().get(jid)
                if not j:
                    return self._err("job not found", 404)
                if j.get("status") == "running":
                    return self._err("This video is being clipped right now. Wait for it to finish.")
                if act == "retry":
                    update(JOBS_F, jid, status="queued", stage="Waiting in line", trace="", log=[])
                    Q.put(jid)
                    return self._json(jobs()[jid])
                with LOCK:
                    d = _load(JOBS_F)
                    d.pop(jid, None)
                    _save(JOBS_F, d)
                src = Path(j.get("source", ""))
                if src.parent == D / "uploads":  # an upload we stored; links leave nothing behind
                    src.unlink(missing_ok=True)
                return self._json({"ok": True})
            m = re.match(r"^/api/(music|sfx)/delete$", u.path)
            if m:
                (D / m.group(1) / Path(b.get("name", "")).name).unlink(missing_ok=True)
                return self._json({"ok": True})
        except posting.PostError as e:
            return self._err(str(e))
        except Exception as e:  # noqa: BLE001
            return self._err(f"{e.__class__.__name__}: {e}"[:300], 500)
        self._err("not found", 404)


def free_port(start: int = 8787) -> int:
    for p in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    return 0


def already_running(ports=range(8787, 8796)) -> str | None:
    import urllib.request
    for p in ports:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{p}/api/state", timeout=0.6) as r:
                d = json.loads(r.read())
            if d.get("data_dir") == str(D):
                return f"http://127.0.0.1:{p}/"
        except Exception:
            continue
    return None


def main(open_browser: bool = True) -> None:
    product.ensure_ffmpeg()
    sound.make_starter_pack(STARTER)
    with LOCK:  # jobs interrupted by a shutdown go back in line
        d = _load(JOBS_F)
        for j in d.values():
            if j.get("status") in ("queued", "running"):
                j["status"] = "queued"
                Q.put(j["id"])
        _save(JOBS_F, d)
    running = already_running()
    if running:  # a second launch just brings up the one that's open (two copies would fight over files)
        print(f"\n  Clip Studio is already open: {running}\n")
        if open_browser:
            webbrowser.open(running)
        return
    threading.Thread(target=worker, daemon=True).start()
    port = free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    url = f"http://127.0.0.1:{port}/"
    print(f"\n  Clip Studio is running: {url}\n  Keep this window open. Close it to stop.\n")
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
