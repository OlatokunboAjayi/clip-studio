"""FFmpeg render: segments -> face-tracked 9:16 -> animated captions -> -14 LUFS audio."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import captions, reframe


def probe(path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,width,height:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    streams = j.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video" or "width" in s), streams[0])
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return {"w": int(v["width"]), "h": int(v["height"]), "duration": float(j["format"]["duration"]),
            "has_audio": has_audio}


def mix_audio(video: str | Path, music: str | Path, out_path: str | Path, db: float = -18.0) -> Path:
    """Mix a background music track ducked at `db` dB under a video's audio (or add audio if silent)."""
    video, music, out_path = Path(video), Path(music), Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    info = probe(video)
    if info.get("has_audio", True):
        fc = f"[1:a]volume={db}dB[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a]"
    else:
        fc = f"[1:a]volume={db}dB,atrim=0:{info['duration']:.3f},asetpts=PTS-STARTPTS[a]"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-stream_loop", "-1", "-i", str(music),
                    "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "160k", "-shortest", str(out_path)], check=True)
    return out_path


def render(src, segments, words, hook_text: str, out_path: Path, cfg: dict) -> Path:
    r = cfg["render"]
    W, H = r["width"], r["height"]
    info = probe(src)
    sw, sh = info["w"], info["h"]
    vertical = sw / sh <= 9 / 16 + 0.01
    cw = int(sh * 9 / 16) // 2 * 2
    base = max(0.0, min(s for s, _ in segments) - 1.0)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_words = captions.remap(words, segments)
    total = sum(e - s for s, e in segments)
    ass_path = out_path.with_suffix(".ass")
    ass_path.write_text(captions.build(out_words, cfg, hook_text, total), encoding="utf-8")
    ass_ref = ass_path.name
    fdir = r.get("fontsdir")
    if fdir and Path(fdir).is_dir():  # bundled fonts: captions look identical on every machine
        local = out_path.parent / "fonts"
        local.mkdir(exist_ok=True)
        for f in Path(fdir).glob("*.ttf"):
            if not (local / f.name).exists():
                (local / f.name).write_bytes(f.read_bytes())
        ass_ref = f"{ass_path.name}:fontsdir=fonts"

    parts = []
    layout = r.get("layout", "auto")
    min_cov = r.get("min_face_coverage", 0.35)
    has_src_audio = info.get("has_audio", True)
    for i, (s, e) in enumerate(segments):
        a, b = s - base, e - base
        head = f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS"
        tail = f"setsar=1,fps={r['fps']}[v{i}]"
        samples = reframe.track(src, s, e) if (r.get("face_track", True) and not vertical and layout != "fit") else []
        coverage = sum(x is not None for _, x in samples) / len(samples) if samples else 0.0
        use_fit = layout == "fit" or (layout != "crop" and (not r.get("face_track", True) or not samples or coverage < min_cov))
        if vertical:
            parts.append(f"{head},scale={W}:{H}:force_original_aspect_ratio=decrease,"
                         f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,{tail}")
        elif use_fit:
            # No speaker on screen (b-roll, slides, wide shot, gameplay): show the whole frame over a blur.
            parts.append(f"{head},split[sa{i}][sb{i}]")
            parts.append(f"[sa{i}]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                         f"boxblur=48:4,eq=brightness=-0.20:contrast=0.45[bg{i}]")
            parts.append(f"[sb{i}]scale={W}:-2:flags=lanczos[fg{i}]")
            parts.append(f"[bg{i}][fg{i}]overlay=(main_w-overlay_w)/2:(main_h-overlay_h)/2,{tail}")
        else:
            keys = reframe.plan(samples, sw, cw) if samples else [(0.0, (sw - cw) // 2 // 2 * 2)]
            parts.append(f"{head},crop={cw}:{sh}:'{reframe.crop_expr(keys)}':0,"
                         f"scale={W}:{H}:flags=lanczos,{tail}")
        if has_src_audio:
            parts.append(f"[0:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[a{i}]")
        else:
            parts.append(f"aevalsrc=0:s=48000:c=stereo:d={b - a:.3f}[a{i}]")
    n = len(segments)
    parts.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vc][ac]")
    zoom = float(r.get("punch_in", 1.10))
    iv = captions.beats(out_words, total) if zoom > 1.0 else []
    if iv:  # hard-cut punch-ins on alternate beats: a pattern interrupt every few seconds
        en = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in iv)
        parts.append("[vc]split[z0][z1]")
        parts.append(f"[z1]crop=iw/{zoom}:ih/{zoom},scale={W}:{H}:flags=lanczos[zz]")
        parts.append(f"[z0][zz]overlay=0:0:enable='{en}'[vz]")
        parts.append(f"[vz]ass={ass_ref}[vout]")
    else:
        parts.append(f"[vc]ass={ass_ref}[vout]")  # relative name: no Windows path escaping
    music = r.get("music")
    music_path = None
    if music:
        mp = Path(music)
        if not mp.is_absolute() and "_root" in cfg:
            mp = Path(cfg["_root"]) / mp
        if mp.exists():
            music_path = mp.resolve()
    # loudnorm produces NaN/Inf on zero-energy silence (aevalsrc=0), crashing the AAC encoder.
    norm_voice = f"loudnorm=I={r['loudness']}:TP=-1.5:LRA=11," if has_src_audio else ""
    if music_path:
        mdb = float(r.get("music_db", -18))
        parts.append(f"[ac]{norm_voice}aresample=48000[avoice]")
        parts.append(f"[1:a]volume={mdb}dB,aresample=48000[amusic]")
        parts.append("[avoice][amusic]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]")
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{base:.3f}", "-i", str(Path(src).resolve()),
               "-stream_loop", "-1", "-i", str(music_path)]
    else:
        parts.append(f"[ac]{norm_voice}aresample=48000[aout]")
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{base:.3f}", "-i", str(Path(src).resolve())]
    cmd += ["-filter_complex", ";".join(parts), "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", r["preset"], "-crf", str(r["crf"]), "-maxrate", str(r.get("maxrate", "3M")),
            "-bufsize", str(r.get("bufsize", "6M")), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out_path.name]
    subprocess.run(cmd, cwd=str(out_path.parent), check=True)
    return out_path
