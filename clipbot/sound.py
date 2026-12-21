"""Music + meme sound effects for finished clips.

- Music: the buyer's own tracks (music/ folder or uploaded in the Studio), ducked under the voice.
- SFX: a starter pack generated locally (boom, whoosh, pop, ding, riser, glitch) plus any sound
  the buyer drops into sfx/. One effect lands on the hook, one on the loudest moment of the clip.
Spotify and other streaming catalogs are not used: their terms forbid putting recordings on video.
"""
from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 44100
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}


def _write(path: Path, x: np.ndarray) -> None:
    x = np.clip(x / (np.abs(x).max() + 1e-9) * 0.95, -1, 1)
    st = (np.stack([x, x], 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(st.tobytes())


def _env(n, a, d):
    t = np.arange(n) / SR
    return np.minimum(1, t / max(a, 1e-4)) * np.exp(-t / d)


def make_starter_pack(dest: Path) -> list[Path]:
    """Deterministic, original effects (no third-party audio, safe to redistribute)."""
    dest.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    out = {}
    n = int(SR * 1.6); t = np.arange(n) / SR      # boom: sub drop + click + saturated tail
    f = 110 * np.exp(-t * 9) + 38
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.002, 0.45)
    boom += 0.5 * rng.normal(0, 1, n) * _env(n, 0.0005, 0.012)
    out["boom"] = np.tanh(2.2 * boom)
    n = int(SR * 0.9); t = np.arange(n) / SR      # whoosh: swept band noise
    noise = rng.normal(0, 1, n); win = np.sin(np.pi * t / t[-1]) ** 2
    sweep = np.cumsum(noise) ; sweep -= np.convolve(sweep, np.ones(40) / 40, "same")
    out["whoosh"] = sweep * win
    n = int(SR * 0.25); t = np.arange(n) / SR     # pop
    out["pop"] = np.sin(2 * np.pi * (900 - 2600 * t) * t) * _env(n, 0.001, 0.04)
    n = int(SR * 1.2); t = np.arange(n) / SR      # ding: two bell partials
    out["ding"] = (np.sin(2 * np.pi * 1568 * t) + 0.5 * np.sin(2 * np.pi * 3136 * t)
                   + 0.25 * np.sin(2 * np.pi * 4704 * t)) * _env(n, 0.002, 0.35)
    n = int(SR * 1.5); t = np.arange(n) / SR      # riser: rising saw + noise into a cut
    fr = 200 + 1800 * (t / t[-1]) ** 2
    saw = 2 * ((np.cumsum(fr) / SR) % 1) - 1
    out["riser"] = (0.6 * saw + 0.4 * rng.normal(0, 1, n)) * (t / t[-1]) ** 2
    n = int(SR * 0.5); t = np.arange(n) / SR      # glitch: bit-crushed stutter
    g = np.sign(np.sin(2 * np.pi * 220 * t)) * (np.floor(t * 40) % 2)
    out["glitch"] = np.round(g * 4) / 4 * _env(n, 0.001, 0.25)
    paths = []
    for k, x in out.items():
        p = dest / f"{k}.wav"
        if not p.exists():
            _write(p, x)
        paths.append(p)
    return paths


def library(music_dir: Path, sfx_dir: Path, starter_dir: Path) -> dict:
    tracks = sorted(p.name for p in music_dir.iterdir() if p.suffix.lower() in AUDIO_EXT)
    sfx = sorted({p.name for p in list(starter_dir.glob("*.wav")) + [q for q in sfx_dir.iterdir()
                                                                       if q.suffix.lower() in AUDIO_EXT]})
    return {"music": tracks, "sfx": sfx}


SOUND_PRESETS = ["brazilian phonk", "funk brasileiro", "phonk drift", "sped up tiktok", "slowed reverb",
                 "uk drill beat", "jersey club", "meme sound effects", "anime edit audio", "hype edit audio"]


def search_sounds(query: str, n: int = 10) -> list[dict]:
    """Find sounds people use in edits: short tracks first. Returns title, duration, link, thumbnail."""
    import yt_dlp
    q = query.strip()[:80]
    out, seen = [], set()
    with yt_dlp.YoutubeDL({"quiet": True, "extract_flat": True, "skip_download": True, "no_warnings": True}) as y:
        for src in (f"ytsearch{n * 2}:{q} audio", f"scsearch{n}:{q}"):
            try:
                ents = (y.extract_info(src, download=False) or {}).get("entries") or []
            except Exception:
                continue
            for e in ents:
                url = e.get("url") or e.get("webpage_url")
                if not url or e.get("id") in seen:
                    continue
                if url and not url.startswith("http"):
                    url = f"https://www.youtube.com/watch?v={e['id']}"
                d = e.get("duration") or 0
                if d and d > 900:  # skip hour-long mixes
                    continue
                seen.add(e.get("id"))
                thumbs = e.get("thumbnails") or []
                out.append({"title": (e.get("title") or "sound")[:90], "dur": int(d or 0), "url": url,
                            "by": (e.get("channel") or e.get("uploader") or "")[:40],
                            "source": "SoundCloud" if "soundcloud" in url else "YouTube",
                            "thumb": thumbs[-1]["url"] if thumbs else ""})
    out.sort(key=lambda r: (r["dur"] == 0, r["dur"] > 240, r["source"] != "YouTube"))
    return out[:n]


def grab_audio(url: str, dest_dir: Path) -> Path:
    """Any sound from a link (TikTok sound or video, YouTube, SoundCloud, Instagram, X...) -> .m4a in the library."""
    import re
    import yt_dlp
    dest_dir.mkdir(parents=True, exist_ok=True)
    opts = {"format": "bestaudio/best", "quiet": True, "noplaylist": True, "no_warnings": True,
            "outtmpl": str(dest_dir / "%(title).60s.%(ext)s"), "restrictfilenames": False,
            "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}]}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=True)
    base = Path(y.prepare_filename(info)).with_suffix(".m4a")
    if not base.exists():  # extractor named it differently: newest audio file wins
        base = max((p for p in dest_dir.iterdir() if p.suffix.lower() in AUDIO_EXT), key=lambda p: p.stat().st_mtime)
    clean = re.sub(r"[^A-Za-z0-9._ -]+", "_", base.name).strip() or "sound.m4a"
    if clean != base.name:
        target = dest_dir / clean
        if target.exists():
            target.unlink()
        base = base.rename(target)
    return base


def _probe_dur(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True).stdout
    try:
        return float(json.loads(out)["format"]["duration"])
    except Exception:
        return 0.0


def loudest_moment(video: Path, skip: float = 2.0) -> float | None:
    """Second where the clip's own audio peaks (a reaction / punchline) - where a meme SFX lands."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "8000",
                          "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32)
    if len(a) < 8000 * (skip + 1):
        return None
    win = 4000
    rms = np.sqrt(np.convolve(a ** 2, np.ones(win) / win, "valid"))
    i0 = int(skip * 8000)
    i = i0 + int(np.argmax(rms[i0:len(rms) - 4000]))
    return round(i / 8000, 2)


def mix(video: Path, out: Path, music: Path | None = None, music_db: float = 18,
        sfx: list[tuple[float, Path]] | None = None, music_start: float = 0.0,
        sound_only: bool = False) -> Path:
    """Voice stays on top: music ducks whenever someone talks; SFX are short and loud.
    sound_only: the chosen sound replaces the video's own audio (trend-style edits)."""
    sfx = sfx or []
    sound_only = bool(sound_only and music)
    dur = _probe_dur(video)
    ins = ["-i", str(video)]
    fc = ["[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,asplit=2[voice][key]"]
    mixes = [] if sound_only else ["[voice]"]
    if sound_only:
        fc.append("[voice]anullsink")
    k = 1
    if music:
        ins += ["-stream_loop", "-1"] + (["-ss", f"{max(0.0, music_start):.2f}"] if music_start else []) \
            + ["-i", str(music)]
        vol = "volume=-1dB" if sound_only else f"volume=-{abs(music_db)}dB"
        fc.append(f"[{k}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                  f"{vol},atrim=0:{dur:.2f},afade=t=out:st={max(0, dur - 1.2):.2f}:d=1.2[bed]")
        if sound_only:
            fc.append("[key]anullsink")
            mixes.append("[bed]")
        else:
            fc.append("[bed][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck]")
            mixes.append("[duck]")
        k += 1
    else:
        fc.append("[key]anullsink")
    for t, p in sfx:
        ins += ["-i", str(p)]
        ms = int(max(0.0, t) * 1000)
        fc.append(f"[{k}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                  f"volume=-6dB,adelay={ms}|{ms}[s{k}]")
        mixes.append(f"[s{k}]")
        k += 1
    if len(mixes) == 1:
        fc.append(f"{mixes[0]}anull[aout]")
    else:
        fc.append("".join(mixes) + f"amix=inputs={len(mixes)}:duration=first:normalize=0,"
                  "alimiter=limit=0.95[aout]")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", ";".join(fc),
                    "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", str(tmp)], check=True)
    tmp.replace(out)
    return out
