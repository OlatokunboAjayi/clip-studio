"""Speech -> word-level timestamps (faster-whisper), cached by content hash."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .models import Sentence, Word

END = (".", "?", "!")


def file_hash(path: str | Path) -> str:
    p = Path(path)
    size = p.stat().st_size
    h = hashlib.sha256(str(size).encode())
    chunk = 8 * 1024 * 1024
    with open(p, "rb") as f:
        h.update(f.read(chunk))
        if size > 2 * chunk:
            f.seek(size - chunk)
            h.update(f.read(chunk))
    return h.hexdigest()


def transcribe(path: str | Path, cfg: dict, cache_dir: str | Path) -> list[Word]:
    """Chunked ASR. One long pass lets an intro's language guess and earlier text derail the
    rest of the video (a 20-min vlog lost 90% of its speech that way), so: 5-min chunks, no
    carry-over context, language locked once a chunk is confident, lenient VAD for noisy audio."""
    cache = Path(cache_dir) / f"{file_hash(path)}.words.v2.json"
    if not cache.exists():
        legacy = Path(cache_dir) / f"{file_hash(path)}.words.json"
        if legacy.exists():
            cache = legacy
    if cache.exists():
        return [Word(**w) for w in json.loads(cache.read_text(encoding="utf-8"))]
    from faster_whisper import WhisperModel  # heavy import, only when needed

    wc = cfg["whisper"]
    model = WhisperModel(wc["model"], device=wc.get("device", "auto"),
                         compute_type=wc.get("compute_type", "int8"))
    # Decode with FFmpeg ourselves: sidesteps PyAV version breakage and handles any container.
    import subprocess

    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    sr, step = 16000, 300 * 16000
    lang, words = wc.get("language"), []
    vad = dict(threshold=0.3, min_silence_duration_ms=500, speech_pad_ms=250)
    for a0 in range(0, len(audio), step):
        chunk = audio[a0:a0 + step]
        if len(chunk) < sr:
            continue
        segments, info = model.transcribe(chunk, word_timestamps=True, vad_filter=True,
                                          vad_parameters=vad, language=lang,
                                          condition_on_previous_text=False)
        if lang is None and info.language_probability >= 0.8:
            lang = info.language
        off = a0 / sr
        words += [Word(w.word.strip(), off + float(w.start), off + float(w.end), float(w.probability))
                  for s in segments for w in (s.words or [])
                  if w.word.strip() and float(w.probability) >= 0.2]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps([w.__dict__ for w in words]), encoding="utf-8")
    return words


def to_sentences(words: list[Word], max_gap: float = 0.9, max_words: int = 40) -> list[Sentence]:
    """Split on punctuation or pauses so every clip starts and ends on a full thought."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        gap = (nxt.start - w.end) if nxt else 99.0
        if w.text.endswith(END) or gap > max_gap or len(cur) >= max_words:
            out.append(Sentence(cur))
            cur = []
    if cur:
        out.append(Sentence(cur))
    return out
