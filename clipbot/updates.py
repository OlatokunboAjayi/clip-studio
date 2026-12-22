"""Update check against GitHub Releases, one-click update on Windows, and support info."""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

from . import product

REPO = "OlatokunboAjayi/clip-studio"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
INSTALL_PS1 = f"https://raw.githubusercontent.com/{REPO}/main/installer/install.ps1"
INSTALL_SH = f"https://raw.githubusercontent.com/{REPO}/main/installer/install.sh"
_cache: dict = {"t": 0.0, "data": None}
_lock = threading.Lock()


def _ver(v: str) -> tuple:
    out = []
    for p in (v or "0").lstrip("vV").split("."):
        n = "".join(ch for ch in p if ch.isdigit())
        out.append(int(n) if n else 0)
    return tuple(out + [0] * (3 - len(out)))


def check(force: bool = False, ttl: float = 6 * 3600) -> dict:
    """{'current','latest','available','notes','url'}; never raises (offline = no update)."""
    with _lock:
        if not force and _cache["data"] and time.time() - _cache["t"] < ttl:
            return _cache["data"]
        res = {"current": product.VERSION, "latest": product.VERSION, "available": False, "notes": "", "url": ""}
        try:
            req = urllib.request.Request(LATEST, headers={"Accept": "application/vnd.github+json",
                                                          "User-Agent": f"ClipStudio/{product.VERSION}"})
            with urllib.request.urlopen(req, timeout=8) as r:
                d = json.loads(r.read())
            tag = d.get("tag_name") or ""
            res.update(latest=tag.lstrip("vV") or product.VERSION, notes=(d.get("body") or "")[:600],
                       url=d.get("html_url") or "", available=_ver(tag) > _ver(product.VERSION))
        except Exception:
            pass
        _cache.update(t=time.time(), data=res)
        return res


def command() -> str:
    if os.name == "nt":
        return ("powershell -ExecutionPolicy Bypass -c \"[Net.ServicePointManager]::SecurityProtocol="
                f"[Net.ServicePointManager]::SecurityProtocol -bor 3072; irm {INSTALL_PS1} | iex\"")
    return f"curl -fsSL {INSTALL_SH} | bash"


def start_update() -> bool:
    """Windows: run the installer in its own window. It closes this app, updates, and reopens it."""
    if os.name != "nt":
        return False
    ps = ("[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072; "
          f"irm {INSTALL_PS1} | iex")
    flags = 0x00000010 | 0x00000200  # CREATE_NEW_CONSOLE | CREATE_NEW_PROCESS_GROUP: survives our exit
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                     creationflags=flags, close_fds=True)
    return True


def support_info(jobs: dict) -> str:
    """Plain text a buyer can paste to support. Secrets are masked; no video names beyond failed jobs."""
    ff = shutil.which("ffmpeg") or str(product.data_dir() / "bin" / "ffmpeg")
    try:
        ffv = subprocess.run([ff, "-version"], capture_output=True, text=True, timeout=10).stdout.split("\n")[0]
    except Exception as e:
        ffv = f"ffmpeg missing ({e.__class__.__name__})"
    s = product.public_settings(product.load_settings())
    from . import license as lic
    lines = [f"Clip Studio {product.VERSION}",
             f"OS: {platform.platform()}  Python {sys.version.split()[0]}  CPU: {platform.processor() or platform.machine()}",
             f"ffmpeg: {ffv}", f"Data folder: {product.data_dir()}",
             f"License: {lic.status().get('tier')}  Posting set up: {bool(s.get('uploadpost_key') and s.get('uploadpost_user'))}",
             "Settings: " + json.dumps({k: v for k, v in s.items() if k not in ("license_key",)})]
    bad = [j for j in jobs.values() if j.get("status") == "failed"][-3:]
    for j in bad:
        lines += [f"--- failed: {j.get('name')} ({j.get('created')}) {j.get('stage')}"] + list(j.get("log", []))[-15:]
        if j.get("trace"):
            lines.append(str(j["trace"])[-1200:])
    return "\n".join(lines)
