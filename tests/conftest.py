"""Shared fixtures: an isolated data folder, a running Studio server, and a tiny test video."""
import json, os, subprocess, sys, tempfile, threading, urllib.request
from pathlib import Path
import pytest

HOME = Path(tempfile.mkdtemp(prefix="clipstudio-test-"))
os.environ["CLIP_HOME"] = str(HOME)  # must be set before clipbot is imported
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from clipbot import product, sound, studio  # noqa: E402


def make_video(path: Path, secs: int = 6) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=540x960:rate=30:d={secs}",
                    "-f", "lavfi", "-i", f"sine=frequency=330:duration={secs}", "-shortest",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)
    return path


@pytest.fixture(scope="session")
def server():
    product.ensure_ffmpeg()
    sound.make_starter_pack(studio.STARTER)
    port = studio.free_port(18787)
    srv = studio.ThreadingHTTPServer(("127.0.0.1", port), studio.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()


def call(base, path, method="GET", body=None, headers=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    h = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(base + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            b = r.read()
            return r.status, (json.loads(b) if r.headers.get("Content-Type", "").startswith("application/json") else b), r.headers
    except urllib.error.HTTPError as e:
        b = e.read()
        try:
            b = json.loads(b)
        except Exception:
            pass
        return e.code, b, e.headers


@pytest.fixture
def seeded_clip(tmp_path):
    """A finished clip on disk, registered in clips.json, as the worker would leave it."""
    raw = make_video(HOME / "workspace" / f"raw_{os.urandom(3).hex()}.mp4")
    cid = "c" + os.urandom(4).hex()
    studio.update(studio.CLIPS_F, cid, id=cid, job="j1", title="HE REALLY SAID THAT", raw=str(raw), dur=6.0,
                  score=0.5, status="ready", created="2026-12-21 20:00", source="test.mp4")
    studio.finish(cid)
    return cid
