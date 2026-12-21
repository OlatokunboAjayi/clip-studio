"""Human review screen + approve/reject (needed for the TikTok audit and for QA-flagged clips)."""
from __future__ import annotations

import html
import json
import os
import time
from pathlib import Path


def rows(store, creator: str | None = None):
    sql = "SELECT * FROM clips WHERE status IN ('ready','rejected','approved','posted')"
    args: tuple = ()
    if creator:
        sql += " AND creator=?"
        args = (creator,)
    return store.q(sql + " ORDER BY created DESC LIMIT 200", args)


def _norm(p: Path) -> str:
    return os.path.normcase(str(p.resolve()))


def _standalone_cards(root: Path, db_paths: set[str]) -> list[tuple[str, str]]:
    cards = []
    for folder in ("gta6_posts", "out", "workspace/clips"):
        d = root / folder
        if not d.exists():
            continue
        for p in sorted(d.rglob("*.mp4")):
            rp = p.resolve()
            if _norm(rp) in db_paths or p.stem.endswith("_small"):
                continue
            try:
                src = rp.as_uri()
            except Exception:
                src = ""
            rel = p.relative_to(root).as_posix()
            card = f"""<div class="c" data-status="file"><video src="{html.escape(src)}" controls preload="metadata"></video>
<div><span class="b" style="background:#6e7681">file</span> <code>{html.escape(rel)}</code>
<h3>{html.escape(p.stem)}</h3>
<p>Standalone video in <code>{html.escape(folder)}</code></p></div></div>"""
            cards.append(("file", card))
    return cards


def page(store, out: Path, creator: str | None = None, root: Path | None = None) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    items: list[tuple[str, str]] = []
    db_paths: set[str] = set()
    for r in rows(store, creator):
        f = json.loads(r["features"] or "{}")
        iss = json.loads(r["issues"] or "[]")
        exists = True
        try:
            rp = Path(r["path"]).resolve()
            db_paths.add(_norm(rp))
            exists = rp.exists()
            src = rp.as_uri()
        except Exception:
            src = ""
            exists = False
        st = r["status"]
        badge = {"ready": "#1a7f37", "approved": "#0969da", "rejected": "#b42318", "posted": "#8250df"}.get(st, "#555")
        creator_lbl = html.escape(r["creator"] or "")
        miss = ' <span class="b" style="background:#9a6700">missing file</span>' if not exists else ""
        cmd_app = f"clip approve {r['id']}"
        cmd_rej = f"clip reject {r['id']}"
        card = f"""<div class="c" data-status="{html.escape(st)}"><video src="{html.escape(src)}" controls preload="metadata"></video>
<div><span class="b" style="background:{badge}">{st}</span>{miss} <code>{r['id']}</code> <small>{creator_lbl}</small>
<h3>{html.escape(r['hook_text'] or r['title'] or '')}</h3>
<p>title: {html.escape(r['title'] or '-')} · score {r['score'] or 0:.2f} · moment {f.get('moment', 0):.2f} ·
 opening {f.get('open_q', 0):.2f} · vlm {f.get('vlm_interest', 0):.2f} ·
 style {html.escape(str(f.get('title_style', '-')))} · policy {r['policy']}</p>
<p class="i">{html.escape('; '.join(iss)) or 'no QA issues'}</p>
<button onclick="cp('{cmd_app}',this)">Copy approve</button> <code>{cmd_app}</code> &nbsp;
<button onclick="cp('{cmd_rej}',this)">Copy reject</button> <code>{cmd_rej}</code></div></div>"""
        items.append((st, card))
    if not creator:
        base_root = Path(root) if root else out.resolve().parent.parent
        items.extend(_standalone_cards(base_root, db_paths))
    counts: dict[str, int] = {}
    for st, _ in items:
        counts[st] = counts.get(st, 0) + 1
    tabs = [f'<button class="tab active" onclick="flt(\'all\',this)">all ({len(items)})</button>']
    for st in ("ready", "approved", "rejected", "posted", "file"):
        if counts.get(st):
            tabs.append(f'<button class="tab" onclick="flt(\'{st}\',this)">{st} ({counts[st]})</button>')
    cards_html = "\n".join(card for _, card in items)
    out.write_text("""<!doctype html><meta charset="utf-8"><title>Clip review</title>
<style>body{font:14px system-ui;margin:20px;background:#111;color:#eee}.bar{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0 20px}
.tab,button{background:#222;color:#eee;border:1px solid #333;padding:4px 10px;border-radius:6px;cursor:pointer}
.tab.active{background:#0969da;border-color:#0969da}.c{display:flex;gap:16px;margin:0 0 20px;background:#1b1b1b;padding:12px;border-radius:10px}
video{width:216px;height:384px;background:#000;border-radius:6px}.b{color:#fff;padding:2px 8px;border-radius:99px;font-size:12px}
.i{color:#f0b429}code{background:#000;padding:2px 6px;border-radius:4px}h3{margin:8px 0}</style>
<h1>Clip review</h1><div class="bar">""" + "".join(tabs) + """</div>
<script>function flt(s,b){document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));b.classList.add('active');
document.querySelectorAll('.c').forEach(e=>e.style.display=(s==='all'||e.dataset.status===s)?'flex':'none')}
function cp(t,b){navigator.clipboard?.writeText(t);let o=b.textContent;b.textContent='Copied!';setTimeout(()=>b.textContent=o,900)}</script>
""" + cards_html, encoding="utf-8")
    return out


def decide(store, clip_id: str, approve: bool) -> bool:
    row = store.q("SELECT creator FROM clips WHERE id=?", (clip_id,))
    if not row:
        return False
    if approve:
        store.x("UPDATE clips SET status='approved', issues='[]' WHERE id=?", (clip_id,))
    else:
        store.x("UPDATE clips SET status='rejected' WHERE id=?", (clip_id,))
    store.x("INSERT INTO events VALUES(?,?,?,?)", (time.time(), row[0]["creator"],
                                                    "human_approve" if approve else "human_reject", clip_id))
    return True
