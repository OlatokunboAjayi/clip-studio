"""Clip Studio product layer: where a buyer's data lives, their settings, and the engine config.

Everything a buyer owns sits in one folder (DATA): settings.json, their music, their clips.
Nothing here points at the seller's accounts.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from . import config as cfgmod

APP = "Clip Studio"
VERSION = "1.1.0"
PKG = Path(__file__).resolve().parent
ASSETS = PKG / "assets"


def data_dir() -> Path:
    if os.environ.get("CLIP_HOME"):
        d = Path(os.environ["CLIP_HOME"])
    elif sys.platform == "win32":
        d = Path(os.environ.get("APPDATA", Path.home())) / "ClipStudio"
    elif sys.platform == "darwin":
        d = Path.home() / "Library" / "Application Support" / "ClipStudio"
    else:
        d = Path.home() / ".clipstudio"
    for sub in ("music", "sfx", "uploads", "workspace", "out"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


DEFAULT_SETTINGS = {
    "license_key": "",
    "clips_per_video": 4,          # how many clips to cut from each upload
    "min_seconds": 15,
    "max_seconds": 45,
    "caption_color": "#FFE600",    # highlighted word
    "captions": True,
    "music_track": "",             # filename in music/ or library/, "" = none
    "music_volume": 18,            # dB below the voice
    "sfx": True,                   # meme sound effects on hook + peak
    "sound_only": False,           # the chosen sound replaces the video's own audio
    "uploadpost_key": "",          # https://upload-post.com API key (posting)
    "uploadpost_user": "",         # the Upload-Post profile name holding their socials
    "platforms": ["youtube"],
    "auto_post": False,
    "ai_key": "",                  # optional Anthropic key: smarter picks + titles
    "whisper_model": "small",
}


def settings_path() -> Path:
    return data_dir() / "settings.json"


def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    p = settings_path()
    if p.exists():
        try:
            s.update(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return s


SECRETS = ("uploadpost_key", "ai_key", "license_key")
MASK = "\u2022" * 4  # written as an escape so no editor or shell can mangle it again


def _clean(k: str, v, cur: dict):
    """Coerce one incoming setting to its type and a sane range. Returns (ok, value)."""
    d = DEFAULT_SETTINGS[k]
    try:
        if isinstance(d, bool):
            return True, bool(v)
        if isinstance(d, int):
            lo, hi = {"clips_per_video": (1, 12), "min_seconds": (8, 60), "max_seconds": (12, 90),
                      "music_volume": (0, 40)}.get(k, (0, 10**6))
            return True, max(lo, min(hi, int(float(v))))
        if isinstance(d, list):
            return True, [str(x) for x in v][:20] if isinstance(v, list) else cur[k]
        v = "" if v is None else str(v).strip()
        if k in SECRETS and v.startswith(MASK):
            return False, None  # the browser echoed the mask back: keep the real key
        if k == "caption_color" and not (len(v) == 7 and v.startswith("#")):
            return False, None
        if k == "whisper_model" and v not in ("tiny", "base", "small", "medium"):
            return False, None
        return True, v[:500]
    except (TypeError, ValueError):
        return False, None


def save_settings(patch: dict) -> dict:
    s = load_settings()
    for k, v in patch.items():
        if k in DEFAULT_SETTINGS:
            ok, val = _clean(k, v, s)
            if ok:
                s[k] = val
    if s["min_seconds"] >= s["max_seconds"]:
        s["max_seconds"] = min(90, s["min_seconds"] + 10)
    tmp = settings_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1), encoding="utf-8")
    tmp.replace(settings_path())
    return s


def public_settings(s: dict) -> dict:
    """Settings for the browser: secrets masked."""
    out = dict(s)
    for k in SECRETS:
        v = out.get(k) or ""
        out[k] = (MASK + v[-4:]) if v else ""
    return out


def engine_config(s: dict | None = None) -> dict:
    """Engine config built from the buyer's settings: free, local, no seller accounts."""
    s = s or load_settings()
    d = data_dir()
    if s.get("ai_key"):
        os.environ["ANTHROPIC_API_KEY"] = s["ai_key"]
    user = {
        "workdir": str(d / "workspace"),
        "whisper": {"model": s.get("whisper_model", "small")},
        "llm": {"enabled": False},
        "vision": {"vlm": bool(s.get("ai_key")), "local": False},
        "signals": {"chat": False, "gameplay": False},
        "clips": {"min_seconds": int(s["min_seconds"]), "max_seconds": int(s["max_seconds"]),
                  "per_video": int(s["clips_per_video"]), "min_per_video": int(s["clips_per_video"]),
                  "max_per_video": int(s["clips_per_video"]), "minutes_per_clip": 1.0},
        "render": {"font": "Anton", "hook_font": "Anton", "font_size": 78,
                   "highlight": s.get("caption_color", "#FFE600"),
                   "fontsdir": str(ASSETS / "fonts"), "music": None},
        "learning": {"explore_rate": 0.1},
        "creators": [{"name": "me", "rights": "own", "privacy": "public"}],
    }
    cfg = cfgmod._merge(cfgmod.DEFAULTS, user)
    cfg["_root"] = str(d)
    return cfg


_MR = "https://ffmpeg.martin-riedl.de/redirect/latest/macos/{arch}/{ch}/{b}.zip"


def _mac(arch: str) -> list[list[str]]:
    return [[_MR.format(arch=arch, ch=ch, b=b) for ch in ("release", "snapshot")] for b in ("ffmpeg", "ffprobe")]


# each entry: one archive, listed as alternative mirrors tried in order
FFMPEG_URLS = {
    "win32": [["https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
               "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"]],
    "darwin-arm64": _mac("arm64"),
    "darwin-x86_64": _mac("amd64"),
    "linux": [["https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"]],
}


def _download(urls: list[str], dest: Path) -> None:
    import requests
    last = None
    for _ in range(3):
        for url in urls:
            try:
                with requests.get(url, stream=True, timeout=120) as r:
                    r.raise_for_status()
                    with open(dest, "wb") as f:
                        for chunk in r.iter_content(1 << 20):
                            f.write(chunk)
                return
            except Exception as e:  # noqa: BLE001
                last = e
    raise RuntimeError(f"download failed: {last}")


def ensure_ffmpeg() -> None:
    """Use the system ffmpeg when present, else a private copy in DATA/bin (downloaded once)."""
    import platform
    import tarfile
    import tempfile
    import zipfile

    exe = ".exe" if sys.platform == "win32" else ""
    bindir = data_dir() / "bin"
    if (bindir / f"ffmpeg{exe}").exists() and (bindir / f"ffprobe{exe}").exists():
        os.environ["PATH"] = str(bindir) + os.pathsep + os.environ.get("PATH", "")
        return
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    key = sys.platform if sys.platform in ("win32", "linux") else f"darwin-{platform.machine()}"
    bindir.mkdir(parents=True, exist_ok=True)
    for urls in FFMPEG_URLS.get(key, FFMPEG_URLS["darwin-x86_64"]):
        with tempfile.TemporaryDirectory() as td:
            arc = Path(td) / ("a.tar.xz" if urls[0].endswith(".tar.xz") else "a.zip")
            _download(urls, arc)
            if arc.suffix == ".zip":
                with zipfile.ZipFile(arc) as z:
                    z.extractall(td)
            else:
                with tarfile.open(arc) as t:
                    t.extractall(td, filter="data")
            for name in ("ffmpeg", "ffprobe"):
                for p in Path(td).rglob(name + exe):
                    if p.is_file():
                        shutil.copy2(p, bindir / p.name)
                        os.chmod(bindir / p.name, 0o755)
                        break
    if not (bindir / f"ffmpeg{exe}").exists():
        raise RuntimeError("Couldn't download ffmpeg. Check your internet and reopen Clip Studio.")
    os.environ["PATH"] = str(bindir) + os.pathsep + os.environ.get("PATH", "")
