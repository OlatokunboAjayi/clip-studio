"""Slick captions (ASS/libass): slide-in word groups, active-word pop, keyword tint, glass hook card,
and a goal-gradient progress bar. Contrast stays >= 4.5:1 (white on dark outline)."""
from __future__ import annotations

import re

from .models import Word

# Words that carry the emotional / informational payload: tinted so the eye lands on them.
EMPHASIS = re.compile(
    r"^(never|always|nobody|everyone|worst|best|secret|crazy|insane|dead|kill|killed|free|million|"
    r"billion|thousand|impossible|stop|wrong|truth|lie|lies|fear|danger|dangerous|mistake|"
    r"actually|literally|first|last|only|biggest|hardest|real|nothing|everything|why|how)\W*$", re.I)
NUMBERISH = re.compile(r"[\d$%]")


def _ass_color(hex_rgb: str) -> str:
    h = hex_rgb.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _c(hex_rgb: str) -> str:  # inline override colour (no alpha byte)
    h = hex_rgb.lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def _t(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def _mask(t: str) -> str:
    from .qa import text_safe
    return t if text_safe(t) else t[0] + "*" * (len(t) - 1)


def _esc(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")")


def is_key(text: str) -> bool:
    return bool(EMPHASIS.match(text.strip()) or NUMBERISH.search(text))


def chunk(words: list[Word], max_words: int = 3, max_chars: int = 15, max_gap: float = 0.45):
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or len(" ".join(x.text for x in cur + [w])) > max_chars
                    or w.start - cur[-1].end > max_gap or cur[-1].text.endswith((".", "?", "!", ","))):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    return groups


def _wrap(text: str, width: int = 18) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + [cur] if cur else lines


def _hook_markup(text: str, accent: str) -> str:
    """Wrapped, uppercased hook with the key word(s) tinted (or the longest word as fallback)."""
    lines = [[w for w in ln.split()] for ln in _wrap(_esc(text.upper()))]
    flat = [w for ln in lines for w in ln]
    keys = {i for i, w in enumerate(flat) if is_key(w)}
    if not keys and flat:
        keys = {max(range(len(flat)), key=lambda i: len(flat[i]))}
    out, i = [], 0
    for ln in lines:
        seg = []
        for w in ln:
            seg.append(f"{{\\c{_c(accent)}}}{w}{{\\r}}" if i in keys else w)
            i += 1
        out.append(" ".join(seg))
    return r"\N".join(out)


def build(words: list[Word], cfg: dict, hook_text: str = "", duration: float = 0.0) -> str:
    r = cfg["render"]
    W, H, fs, font = r["width"], r["height"], r["font_size"], r["font"]
    hl = r["highlight"]
    emph = r.get("emphasis", "#7CFFB2")
    hook_font = r.get("hook_font", font)
    cap_mv = int(H * 0.30)
    cap_y = H - cap_mv  # bottom anchor used by the slide-in
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Cap,{font},{fs},&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0.5,0,1,5,3,2,80,80,{cap_mv},1",
        # glass hook card: translucent dark box (BorderStyle 3 uses the outline colour as the box)
        f"Style: Hook,{hook_font},{int(fs * 1.02)},&H00FFFFFF,&H00FFFFFF,&H70141414,&H00000000,-1,0,0,0,100,100,1.5,0,3,26,0,8,90,90,{int(H * 0.12)},1",
        "Style: Bar,Arial,20,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    dur = duration or (words[-1].end if words else 0.0)
    if r.get("progress_bar", True) and dur > 1:
        y, h = int(H * 0.045), 10
        box = f"m 0 0 l {W} 0 {W} {h} 0 {h}"
        lines.append(f"Dialogue: 2,{_t(0)},{_t(dur)},Bar,,0,0,0,,{{\\an7\\pos(0,{y})\\p1\\bord0\\shad0"
                     f"\\1c&HFFFFFF&\\1a&HC8&}}{box}{{\\p0}}")
        lines.append(f"Dialogue: 3,{_t(0)},{_t(dur)},Bar,,0,0,0,,{{\\an7\\pos(0,{y})\\p1\\bord0\\shad0"
                     f"\\1c{_c(hl)}\\fscx0\\t(0,{int(dur * 1000)},\\fscx100)}}{box}{{\\p0}}")
    if hook_text:
        hy = int(H * 0.12)
        end = (dur or 2.9) if r.get("hook_persist") else min(r.get("hook_seconds", 2.9), dur or 2.9)
        lines.append(f"Dialogue: 1,{_t(0.04)},{_t(end)},Hook,,0,0,0,,"
                     f"{{\\an8\\move({W // 2},{hy - 34},{W // 2},{hy},0,170)\\fad(90,{200 if end < (dur or 0) - 1 else 0})\\blur0.4}}"
                     f"{_hook_markup(hook_text, hl)}")
    groups = chunk(words)
    for gi, g in enumerate(groups):
        nxt_start = groups[gi + 1][0].start if gi + 1 < len(groups) else g[-1].end + 0.4
        for wi, w in enumerate(g):
            start = w.start
            end = g[wi + 1].start if wi + 1 < len(g) else min(g[-1].end + 0.25, nxt_start)
            if end - start < 0.04:
                continue
            parts = []
            for k, x in enumerate(g):
                txt = _esc(_mask(x.text).upper())
                if k == wi:
                    parts.append(f"{{\\c{_c(hl)}\\fscx90\\fscy90\\t(0,80,\\fscx116\\fscy116)"
                                 f"\\t(80,160,\\fscx106\\fscy106)}}{txt}{{\\r}}")
                elif is_key(x.text):
                    parts.append(f"{{\\c{_c(emph)}}}{txt}{{\\r}}")
                else:
                    parts.append(txt)
            enter = ""
            if wi == 0:  # each new group glides up 18px and fades in (spatial continuity, ~110ms)
                enter = f"\\an2\\move({W // 2},{cap_y + 18},{W // 2},{cap_y},0,110)\\fad(60,0)"
            lines.append(f"Dialogue: 0,{_t(start)},{_t(end)},Cap,,0,0,0,,{{\\blur0.5{enter}}}{' '.join(parts)}")
    return "\n".join(lines) + "\n"


def beats(words: list[Word], total: float, lead: float = 2.9, min_gap: float = 3.4) -> list[tuple[float, float]]:
    """Punch-in intervals (output timeline). Hard-cut zoom on alternate beats at sentence/pause
    boundaries, never during the hook, never faster than min_gap (pattern interrupt without nausea)."""
    if total <= lead:
        return []
    cuts, last = [], lead
    for i, w in enumerate(words):
        nxt = words[i + 1].start if i + 1 < len(words) else total
        if w.end > last + min_gap and (w.text.endswith((".", "?", "!")) or nxt - w.end > 0.5):
            if total - w.end > 1.5:
                cuts.append(round(w.end, 2))
                last = w.end
    out, zoomed = [], False
    edges = [lead] + cuts + [total]
    for a, b in zip(edges, edges[1:]):
        zoomed = not zoomed
        if zoomed:
            out.append((a, b))
    return out


def remap(words: list[Word], segments: list[tuple[float, float]]) -> list[Word]:
    """Source-time words -> output timeline after segments are concatenated."""
    out, offset = [], 0.0
    for s, e in segments:
        for w in words:
            if w.start >= s - 0.01 and w.end <= e + 0.05:
                out.append(Word(w.text, w.start - s + offset, min(w.end, e) - s + offset, w.prob))
        offset += e - s
    return out

