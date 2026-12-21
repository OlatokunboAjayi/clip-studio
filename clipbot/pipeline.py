"""Engine: source -> ranked clips -> render -> QA -> post -> learn. Fully hands-off in autopilot."""
from __future__ import annotations

import json
import random
import re
import statistics
import time
from pathlib import Path

from . import candidates as cand_mod
from . import config as cfgmod
from . import llm, psychology, qa, render, youtube
from .learn import Learner
from .memory import Embedder, affinity
from .signals import AudioSignal, scene_cuts
from . import events, reward as reward_mod, rights, titles, vision
from .store import Store
from .transcribe import file_hash, to_sentences, transcribe

LEAD_FILLERS = {"so", "um", "uh", "and", "but", "like", "yeah", "okay", "ok", "well", "right",
                "anyway", "basically", "literally", "mm", "hmm", "oh"}
HOOK_OK = re.compile(r"[?!0-9$%]|\b(you|your|i|i'm|my|he|she|they|we|never|why|how|what|secret|"
                     r"wrong|crazy|insane|almost|nobody|actually|worst|best|didn'?t|can'?t|won'?t|"
                     r"stop|nothing|everything|truth|real reason)\b", re.I)


def good_hook(t: str) -> bool:
    """A hook must create tension (question, number, stakes word, person) - not label a topic."""
    t = (t or "").strip()
    words = t.split()
    if not words or len(words) > 9:
        return False
    caps = sum(w[:1].isupper() for w in words) / len(words)
    if caps >= 0.7 and not re.search(r"[?!0-9$%]", t):  # Title Case Noun Phrase = a label
        return False
    return bool(HOOK_OK.search(t))


DISFLUENT = {"just", "like", "um", "uh", "basically", "literally", "kinda", "sorta"}


def _disfluency_clean(toks: list[str]) -> list[str]:
    """Drop stutters ("it's just it's") and verbal fillers so the on-screen hook reads clean."""
    out: list[str] = []
    for t in toks:
        k = re.sub(r"[^a-z']", "", t.lower())
        if k in DISFLUENT:
            continue
        if out and re.sub(r"[^a-z']", "", out[-1].lower()) == k:
            continue
        out.append(t)
    return out


def extractive_hook(c) -> str:
    """Truthful fallback: the clip's own most tension-loaded line, filler stripped, <=7 words."""
    def score(s):
        t = s.text
        n = len(t.split())
        return (2 * ("?" in t) + 1.5 * ("!" in t) + len(psychology.NUM.findall(t))
                + psychology._hits(psychology.CURIOSITY + psychology.CONTRARIAN, t)
                + sum(w in psychology.EMOTION for w in psychology._tok(t)) + (3 <= n <= 12))
    best = max(c.sentences[: max(3, len(c.sentences) // 2)], key=score)
    toks = _disfluency_clean(best.text.split())
    while len(toks) > 3 and re.sub(r"[^a-z']", "", toks[0].lower()) in LEAD_FILLERS:
        toks = toks[1:]
    text = " ".join(toks[:7]).rstrip(",;")
    return text + ("…" if len(toks) > 7 else "")


VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}


def ingest(src: str, dest: Path) -> Path:
    if re.match(r"https?://", src):
        import yt_dlp
        dest.mkdir(parents=True, exist_ok=True)
        opts = {"outtmpl": str(dest / "%(id)s.%(ext)s"), "format": "bv*[height<=1080]+ba/b",
                "merge_output_format": "mp4", "quiet": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(src, download=True)
        meta = {k: (info.get(k) or "") for k in ("title", "channel", "uploader")}
        meta["description"] = (info.get("description") or "")[:400]
        (dest / f"{info['id']}.meta.json").write_text(json.dumps(meta), encoding="utf-8")
        from .watch import downloaded_path
        return downloaded_path(dest, info)
    return Path(src).resolve()


class Engine:
    def __init__(self, cfg: dict, log=print):
        self.cfg, self.log = cfg, log
        self.work = Path(cfg["workdir"])
        self.store = Store(self.work / "clip.db")
        self._emb = None

    @property
    def emb(self) -> Embedder:
        if self._emb is None:
            self._emb = Embedder(self.cfg["embeddings"]["model"])
        return self._emb

    # ---------- making clips ----------
    def make(self, src: str, creator: str) -> list[dict]:
        cfg = self.cfg
        rights.require(cfg, cfgmod.creator(cfg, creator))  # never download or clip without a grant
        path = ingest(src, self.work / "sources")
        sid = file_hash(path)
        self.log(f"[bold]source[/] {path.name}  [dim]{sid[:10]}[/]")
        words = transcribe(path, cfg, self.work / "cache")
        sentences = to_sentences(words)
        self.log(f"transcribed {len(words)} words / {len(sentences)} sentences")
        audio = AudioSignal(path)
        cuts = scene_cuts(path) if cfg["signals"]["scenes"] else []

        learner = Learner(self.store, creator, cfg)
        V, R = self.store.rewarded_vecs(self.emb.name, creator)
        if V is None:
            V, R = self.store.rewarded_vecs(self.emb.name)  # pooled memory across friends

        total = len(audio.db) * audio.hop
        k_clips, n_short = events.clip_count(total, cfg)
        cc0 = cfgmod.creator(cfg, creator)
        wpm = len(words) / max(1.0, total / 60.0)
        mode = cc0.get("mode") or ("moments" if wpm < 8 else "hybrid")
        vis = events.motion(path) if cfg["signals"].get("motion", True) else None
        chat_c = game_c = None
        sc = cfg["signals"]
        if sc.get("chat", True) and re.fullmatch(r"[\w-]{11}", Path(path).stem):
            try:
                from . import chat as chat_mod
                cf = chat_mod.fetch(Path(path).stem, self.work / "chat")
                if cf:
                    msgs = chat_mod.parse(cf)
                    if len(msgs) >= 50:
                        chat_c = chat_mod.curve(msgs, total)
                        self.log(f"chat replay: {len(msgs)} messages as a signal")
            except Exception as e:  # noqa: BLE001
                self.store.log(creator, "chat_error", str(e)[:200])
        if sc.get("gameplay"):
            from . import gameplay
            g = gameplay.curve(path, total)
            if g is not None:
                game_c = gameplay.to_events_grid(g, int(total / events.HOP) + 1)
        mcurve = events.curve(audio, words, cuts, vis, chat_c, game_c)
        pks = events.peaks(mcurve, max(k_clips * 2, 6))
        cands = [] if mode == "moments" else cand_mod.generate(sentences, sid, creator, cfg)
        if mode != "speech":
            lo, hi = cfg["clips"]["min_seconds"], cfg["clips"]["max_seconds"]
            cands += events.windows(pks, total, lo, hi, sentences, sid, creator)
        if not cands and mode == "moments":
            cands = cand_mod.generate(sentences, sid, creator, cfg)
        for c in cands:  # local speech density, not a per-video guess, decides what can be quoted
            if mode == "moments" or not hasattr(c, "textless"):
                c.textless = mode == "moments" or events.density(c.sentences, c.duration) < events.SPEECH_WPM
        self.log(f"mode {mode}  ({wpm:.0f} words/min)  {len(pks)} moment peaks  target {k_clips} clips")
        mw = cfg.get("moments", {}).get("weight", 2.0)
        if not cands:
            self.log("[yellow]no candidate windows (video too short?)[/]")
            return []
        for c in cands:
            c.features = psychology.features(c, audio, cuts)
            events.tag(c, mcurve)
            c.arm = psychology.classify_arm(c.features)
            c.score = learner.score(c.features, c.arm) + mw * c.features["moment"]
        short = cand_mod.nms(cands, n_short)

        vecs = self.emb.encode([c.text for c in short])
        prof = cfgmod.creator(cfg, creator).get("profile", "")
        judged = llm.judge(short, cfg, self.store, prof)
        self.log(f"shortlist {len(short)} / {len(cands)} windows  ·  llm judge: "
                 f"{'[green]on[/]' if judged else '[yellow]off[/]'}")
        for c, v in zip(short, vecs):
            c.features = psychology.features(c, audio, cuts)
            aff, conf = affinity(v, V, R)
            c.features["memory_affinity"] = aff
            events.tag(c, mcurve)
            c.score = learner.score(c.features, c.arm, aff, conf) + mw * c.features["moment"]

        vc = cfg["vision"]
        if vc.get("gate", True):  # step 2: cheap visual opening gate, judged vs this video's own frames
            norm = vision.VideoNorm(path, total)
            for c in short:
                oq = vision.opening_quality(path, c.start, norm)
                pk = getattr(c, "peak_t", None)
                if pk and pk - c.start > 8:  # a cold-open teaser would start at the peak instead
                    alt = vision.opening_quality(path, pk - 1.2, norm)
                    if alt["q"] > oq["q"]:
                        oq = alt
                c.features["open_q"] = oq["q"]
                c.open_why = oq["why"] if oq["fail"] else []
                c.open_fail = bool(oq["fail"])
                c.score += vc.get("gate_weight", 1.0) * (oq["q"] - 0.5)
        if vc.get("vlm", True):  # step 3: VLM judge on the best few windows only
            top = [c for c in sorted(short, key=lambda c: c.score, reverse=True) if not getattr(c, "open_fail", False)]
            n = vision.judge(top[: vc.get("top_n", 6)], path, cfg, self.store, self.log)
            for c in short:
                if "vlm_interest" in c.features:
                    c.score += vc.get("weight", 1.0) * (c.features["vlm_interest"] - 0.5) \
                        + 0.5 * vc.get("weight", 1.0) * (c.features.get("vlm_opening", 0.5) - 0.5)
            self.log(f"vision: gate on {len(short)} windows, VLM judged {n}")
        picks = self._select(short, k_clips, cfg["learning"]["explore_rate"])
        self.store.add_source(sid, creator, str(path))
        snip = {c.id: " ".join(w.text for w in words if c.peak_t - 12 <= w.start <= c.peak_t + 6)
                for c in picks if events.is_textless(c) and getattr(c, "peak_t", None) is not None}
        ctx_hooks = llm.moment_hooks(snip, cfg, self.store, prof)
        meta = Path(path).with_suffix(".meta.json")
        srcname = ""
        if meta.exists():
            m = json.loads(meta.read_text(encoding="utf-8"))
            srcname = f"{m.get('title', '')} ({m.get('channel') or m.get('uploader') or ''}) {m.get('description', '')[:200]}"
        tres = titles.choose({c.id: {"text": c.text, "vlm": getattr(c, "vlm_desc", "")} for c in picks},
                             srcname, cfg, self.store, creator, prof) if cfg["titles"].get("facts_first", True) else {}
        out = []
        self.log(f"cutting {len(picks)} clips")
        for c in picks:
            self._plan_segments(c, audio)
            if events.is_textless(c):  # no speech to quote: open-loop hook, peak flashed first
                c.hook_text = ctx_hooks.get(c.id) or events.moment_hook(c)
            elif not good_hook(c.hook_text):  # small LLMs write topic labels; enforce a real hook
                c.hook_text = extractive_hook(c)
            if c.id in tres:  # plain, faithful who/what/stake title; style chosen by the bandit
                t = tres[c.id]
                c.title = t["title"]
                if good_hook(t["title"]):
                    c.hook_text = t["title"]
                c.features["title_style"], c.features["title_prop"] = t["style"], t["propensity"]
            if not qa.text_safe(c.hook_text) or len(c.hook_text.split()) < 3:
                c.hook_text = "" if events.is_textless(c) else extractive_hook(c)
                if not qa.text_safe(c.hook_text) or len(c.hook_text.split()) < 3:
                    c.hook_text = ""
            if not qa.text_safe(c.title):
                c.title = c.hook_text
            if not c.title.strip():
                c.title = c.hook_text if events.is_textless(c) else c.sentences[0].text[:80]
            if len(c.title.split()) < 3:  # "What's up?" or nothing: use the most substantial safe line
                lines = [x.text.strip() for x in getattr(c, "sentences", []) if qa.text_safe(x.text)]
                best = max(lines, key=lambda x: min(len(x.split()), 14), default="")
                if len(best.split()) >= 3:
                    c.title = best[:80].rsplit(" ", 1)[0] if len(best) > 80 else best
                elif c.hook_text:
                    c.title = c.hook_text
            dst = self.work / "clips" / creator / f"{c.id}.mp4"
            rcfg = cfg
            if any(k in cc0 for k in ("music", "music_db", "layout", "face_track")):
                rcfg = dict(cfg, render=dict(cfg["render"]))
                for rk in ("music", "music_db", "layout", "face_track"):
                    if rk in cc0:
                        rcfg["render"][rk] = cc0[rk]
            try:
                render.render(path, c.segments, words, c.hook_text, dst, rcfg)
                issues = qa.check(dst, c, rcfg)
            except Exception as e:
                issues = [f"render failed: {e}"]
            status = "ready" if not issues else "rejected"
            c.features["segments"] = c.segments
            self.store.save_clip(c, str(dst), status, issues)
            self.store.put_vec(c.id, creator, self.emb.name, vecs[short.index(c)])
            out.append({"id": c.id, "score": c.score, "arm": c.arm, "policy": c.policy,
                        "title": c.title, "dur": sum(e - s for s, e in c.segments),
                        "status": status, "issues": issues, "path": str(dst)})
        try:
            from . import review as rv
            rv.page(self.store, self.work / "review.html", root=Path(cfg["_root"]))
        except Exception:
            pass
        return out

    @staticmethod
    def _overlaps(c, chosen, frac: float = 0.25, sep: float = 40.0) -> bool:
        """Same moment twice = same content posted twice: block time overlap or shared peak."""
        for o in chosen:
            ov = min(c.end, o.end) - max(c.start, o.start)
            if ov > frac * min(c.end - c.start, o.end - o.start):
                return True
            pc, po = getattr(c, "peak_t", None), getattr(o, "peak_t", None)
            if pc is not None and po is not None and abs(pc - po) < sep:
                return True
        return False

    @staticmethod
    def _select(short, k: int, explore: float):
        ranked = sorted(short, key=lambda c: c.score, reverse=True)
        ok = [c for c in ranked if qa.standalone_ok(c) and not getattr(c, "open_fail", False)]
        ranked = ok if ok else ranked  # only fall back to rejected candidates if none pass QA gates
        picks = []
        for c in ranked:
            if len(picks) < k and not Engine._overlaps(c, picks):
                picks.append(c)  # noqa
        rest = [c for c in ranked if c not in picks]
        # Each slot has `explore` chance of being a random non-top pick: an honest baseline
        # so `clip stats` can prove the model beats chance, and the learner sees new territory.
        n = sum(random.random() < explore for _ in range(len(picks)))
        swapped = 0
        for r in random.sample(rest, len(rest)):
            if swapped >= n:
                break
            keep = picks[:len(picks) - 1 - swapped]
            if Engine._overlaps(r, keep):
                continue
            r.policy = "explore"
            picks[len(picks) - 1 - swapped] = r
            swapped += 1
        for c in picks:  # logged so off-policy evaluation (IPS) is possible later
            c.features["propensity"] = round(explore / max(1, len(rest)), 4) if c.policy == "explore" \
                else round(1 - explore, 4)
        return picks

    def _plan_segments(self, c, audio) -> None:
        """Cold-open teaser: if the opening is weak, flash the clip's peak moment first."""
        # silence-tightening a clip with no speech deletes the clip (one 38 s window shrank to 0.6 s)
        main_segs = [(c.start, c.end)] if events.is_textless(c) else self._tighten(c)
        main = (main_segs[0][0], main_segs[-1][1])
        c.segments = main_segs
        pk = getattr(c, "peak_t", None)
        if self.cfg["render"]["teaser"] and pk and pk - c.start > 8 and \
                (events.is_textless(c) or psychology.hook_strength(c.features) < 1.2):
            c.segments = [(pk - 1.2, pk + 1.8)] + main_segs  # cold-open on the payoff, then build-up
            c.features["teaser"] = 1.0
            return
        if not self.cfg["render"]["teaser"] or psychology.hook_strength(c.features) >= 1.2:
            return
        best, best_v = None, 0.0
        for s in c.sentences[1:]:
            d = s.end - s.start
            if not 1.2 <= d <= 4.5 or s.start - c.start < 6:
                continue
            t = s.text
            v = (audio.peak_z(s.start, s.end) + 1.5 * ("!" in t) - 2.0 * ("?" in t)
                 + 0.7 * sum(w in psychology.EMOTION for w in psychology._tok(t))
                 + psychology._hits(psychology.CONTRARIAN, t))
            if v > best_v:
                best, best_v = s, v
        if best is not None and best_v > 1.5:
            ws = best.words
            while len(ws) > 2 and re.sub(r"[^a-z']", "", ws[0].text.lower()) in LEAD_FILLERS:
                ws = ws[1:]
            c.segments = [(ws[0].start - 0.03, best.end + 0.15)] + main_segs
            c.features["teaser"] = 1.0

    def _tighten(self, c) -> list[tuple[float, float]]:
        """Retention editing: zero lead-in breath, and jump-cut any pause longer than max_pause."""
        r = self.cfg["render"]
        cc = cfgmod.creator(self.cfg, c.creator)
        gap_max, pad = cc.get("max_pause", r.get("max_pause", 0.55)), 0.12
        words = c.words
        # Drop throat-clearing openers ("so", "um", "and", "like"...): the first word must carry meaning.
        while len(words) > 6 and re.sub(r"[^a-z']", "", words[0].text.lower()) in LEAD_FILLERS:
            words = words[1:]
        if not cc.get("tighten", r.get("tighten", True)) or not words:
            return [(max(0.0, c.start - 0.03), c.end + 0.25)]
        segs, s = [], max(0.0, words[0].start - 0.03)  # start ON the first syllable
        for a, b in zip(words, words[1:]):
            if b.start - a.end > gap_max:
                segs.append((s, a.end + pad))
                s = b.start - pad
        segs.append((s, words[-1].end + 0.25))
        while len(segs) > 16:  # keep the ffmpeg graph sane: merge the smallest gap
            i = min(range(len(segs) - 1), key=lambda k: segs[k + 1][0] - segs[k][1])
            segs[i:i + 2] = [(segs[i][0], segs[i + 1][1])]
        return segs

    # ---------- posting + learning ----------
    def _creds(self, creator: str):
        cc = cfgmod.creator(self.cfg, creator)
        token = cfgmod.rel(self.cfg, cc.get("youtube_token", f"./secrets/{creator}.json"))
        return youtube.creds(token, cfgmod.rel(self.cfg, self.cfg["youtube"]["client_secrets"]))

    def post_diagnostics(self, creator: str) -> str:
        g = self.cfg["guardrails"]
        cc = cfgmod.creator(self.cfg, creator)
        if self.paused(creator):
            return "paused (STOP file or low recent reward)"
        if not rights.allowed(self.cfg, cc):
            return f"no active rights for '{creator}' (run: clip rights add -u {creator} ...)"
        if not cfgmod.rel(self.cfg, self.cfg["youtube"]["client_secrets"]).exists():
            return "missing YouTube client_secret.json"
        if cc.get("post", True) is False:
            return f"post: false in clip.yaml for '{creator}'"
        tok = cfgmod.rel(self.cfg, cc.get("youtube_token", f"./secrets/{creator}.json"))
        if not tok.exists():
            return f"OAuth token missing (run: clip auth -u {creator})"
        day_ago = time.time() - 86400
        recent = self.store.q("SELECT posted_at FROM clips WHERE creator=? AND posted_at>? ORDER BY posted_at DESC",
                              (creator, day_ago))
        if len(recent) >= cc.get("daily_cap", g["daily_cap"]):
            return f"daily cap reached ({len(recent)}/{cc.get('daily_cap', g['daily_cap'])})"
        if recent and time.time() - recent[0]["posted_at"] < g["min_gap_minutes"] * 60:
            return f"min gap not elapsed ({g['min_gap_minutes']}m)"
        ready = self.store.q(
            "SELECT path FROM clips WHERE creator=? AND status IN ('approved','ready')",
            (creator,))
        if not any(Path(r["path"]).exists() for r in ready):
            return f"no ready/approved clips for '{creator}'"
        return "ready"

    def account_status(self) -> list[dict]:
        out = []
        for cc in self.cfg.get("creators", []):
            name = cc["name"]
            tok = cfgmod.rel(self.cfg, cc.get("youtube_token", f"./secrets/{name}.json"))
            rt_mode = cc.get("rights")
            rt_ok = rights.allowed(self.cfg, cc)
            rt_label = rt_mode if rt_mode in rights.OPEN_MODES else ("granted" if rt_ok else "missing")
            counts = {r["status"]: r["n"] for r in self.store.q(
                "SELECT status, COUNT(*) AS n FROM clips WHERE creator=? GROUP BY status", (name,))}
            ready_n = counts.get("ready", 0) + counts.get("approved", 0)
            out.append({
                "creator": name,
                "token_path": str(tok.name),
                "token_ok": tok.exists(),
                "rights": rt_label,
                "rights_ok": rt_ok,
                "post": cc.get("post", True) is not False,
                "privacy": cc.get("privacy", "public"),
                "ready": ready_n,
                "approved": counts.get("approved", 0),
                "posted": counts.get("posted", 0) + counts.get("learned", 0),
                "rejected": counts.get("rejected", 0),
                "watch": len(cc.get("watch", [])),
                "why": self.post_diagnostics(name),
            })
        return out

    def post_due(self, creator: str) -> str | None:
        g = self.cfg["guardrails"]
        cc = cfgmod.creator(self.cfg, creator)
        if self.paused(creator):
            return None
        if not rights.allowed(self.cfg, cc):
            return None  # revoked or expired grant: queued clips stay put
        if not cfgmod.rel(self.cfg, self.cfg["youtube"]["client_secrets"]).exists():
            return None  # posting not set up yet: keep clipping, queue stays 'ready'
        if cc.get("post", True) is False:
            return None
        day_ago = time.time() - 86400
        recent = self.store.q("SELECT posted_at FROM clips WHERE creator=? AND posted_at>? ORDER BY posted_at DESC",
                              (creator, day_ago))
        if len(recent) >= cc.get("daily_cap", g["daily_cap"]):
            return None
        if recent and time.time() - recent[0]["posted_at"] < g["min_gap_minutes"] * 60:
            return None
        ready = self.store.q(
            "SELECT * FROM clips WHERE creator=? AND status IN ('approved','ready') "
            "ORDER BY (status='approved') DESC, score DESC",
            (creator,))
        row = next((r for r in ready if Path(r["path"]).exists()), None)
        if not row:
            return None
        tags = cc.get("tags", []) + ["shorts"]
        desc = f"{row['title']}\n\n#shorts " + " ".join(f"#{t}" for t in cc.get("tags", []))
        credit = rights.credit_line(self.cfg, cc)
        if credit:
            desc += f"\n\n{credit}"
        vid = youtube.upload(self._creds(creator), Path(row["path"]), row["title"], desc, tags,
                             cc.get("privacy", "public"), self.cfg["youtube"]["category_id"])
        self.store.x("UPDATE clips SET status='posted', platform='youtube', platform_id=?, posted_at=? WHERE id=?",
                     (vid, time.time(), row["id"]))
        self.store.log(creator, "posted", f"{row['id']} -> {vid}")
        return vid

    def sync(self, creator: str) -> int:
        """Pull analytics for matured posts and feed rewards into the learners."""
        after = self.cfg["youtube"]["sync_after_hours"] * 3600
        rows = self.store.q("""SELECT * FROM clips WHERE creator=? AND status='posted' AND reward IS NULL
                               AND posted_at < ?""", (creator, time.time() - after))
        if not rows or not cfgmod.rel(self.cfg, self.cfg["youtube"]["client_secrets"]).exists():
            return 0
        c = self._creds(creator)
        hist = self.store.q("SELECT metrics FROM clips WHERE creator=? AND metrics IS NOT NULL "
                            "ORDER BY posted_at DESC", (creator,))
        trail = reward_mod.trailing(hist)  # trailing-20 medians: reward is relative to the channel itself
        learner = Learner(self.store, creator, self.cfg)
        for r in rows:
            m = youtube.metrics(c, r["platform_id"], r["posted_at"])
            rew, parts = reward_mod.norm_reward(m, trail)
            feats = json.loads(r["features"])
            learner.update(feats, r["arm"], rew)
            if feats.get("title_style"):
                titles.StyleBandit(self.store, creator).update(feats["title_style"], rew)
            self.store.log(creator, "reward_parts", f"{r['id']} {parts}")
            self.store.x("UPDATE clips SET reward=?, metrics=?, synced_at=?, status='learned' WHERE id=?",
                         (rew, json.dumps(m), time.time(), r["id"]))
            self.store.log(creator, "learned", f"{r['id']} reward={rew:.2f} views={m.get('views')}")
        return len(rows)

    def poll_early(self, creator: str) -> int:
        """Record views/likes ~1h and ~24h after posting (Analytics lags 48-72h; this is the early signal)."""
        if not cfgmod.rel(self.cfg, self.cfg["youtube"]["client_secrets"]).exists():
            return 0
        rows = self.store.q("SELECT id, platform_id, posted_at FROM clips WHERE creator=? AND platform_id IS NOT NULL "
                            "AND posted_at IS NOT NULL AND posted_at > ?", (creator, time.time() - 3 * 86400))
        n, c = 0, None
        for r in rows:
            age = (time.time() - r["posted_at"]) / 3600
            for bucket in (1, 24):
                if age < bucket or self.store.q("SELECT 1 FROM early WHERE clip_id=? AND age_h=?", (r["id"], bucket)):
                    continue
                c = c or self._creds(creator)
                e = youtube.early(c, r["platform_id"])
                self.store.x("INSERT INTO early VALUES(?,?,?,?,?)", (r["id"], bucket, e["views"], e["likes"], time.time()))
                n += 1
        return n

    def paused(self, creator: str) -> bool:
        if (Path(self.cfg["_root"]) / "STOP").exists():
            return True
        g = self.cfg["guardrails"]
        rows = self.store.q("SELECT reward FROM clips WHERE creator=? AND reward IS NOT NULL ORDER BY posted_at DESC LIMIT ?",
                            (creator, g["pause_window"]))
        return len(rows) >= g["pause_window"] and \
            statistics.mean(r["reward"] for r in rows) < g["pause_if_reward_below"]

    def scan_inbox(self, creator: str) -> list[Path]:
        cc = cfgmod.creator(self.cfg, creator)
        inbox = cfgmod.rel(self.cfg, cc.get("inbox", f"./inbox/{creator}"))
        inbox.mkdir(parents=True, exist_ok=True)
        return [p for p in sorted(inbox.iterdir()) if p.suffix.lower() in VIDEO_EXT
                and not self.store.has_source(file_hash(p))]

    def tick(self) -> None:
        from .watch import Watcher
        watcher = Watcher(self)
        for cc in self.cfg["creators"]:
            name = cc["name"]
            if (Path(self.cfg["_root"]) / "STOP").exists():
                self.log("[yellow]STOP file present: halting[/]")
                return
            watcher.run(cc)  # new uploads on their channels
            for p in self.scan_inbox(name):  # files dropped in their inbox
                self.make(str(p), name)
            try:
                self.sync(name)
                self.poll_early(name)
                vid = self.post_due(name)
                if vid:
                    self.log(f"[green]posted[/] {name}: https://youtube.com/shorts/{vid}")
            except Exception as e:
                self.store.log(name, "error", str(e)[:300])
                self.log(f"[red]{name}: {e}[/]")
