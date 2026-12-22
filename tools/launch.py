"""Fill in the seller details everywhere, in one go, then check nothing was missed.

  python tools/launch.py --check                         # list what's still missing
  python tools/launch.py --name "Ajayi Media LLC" --email support@example.com --refund-days 14 \
      --lifetime-id XXX --starter-id YYY --unlimited-id ZZZ \
      --lifetime-url https://... --starter-url https://... --unlimited-url https://... --store-url https://...

Writes: clipbot/license.py (product IDs), legal/*.md, LICENSE, README.md, START HERE.txt,
site/index.html and docs/index.html (buy buttons + footer links), docs/legal/*.html (rendered policies).
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT_FILES = ["LICENSE", "README.md", "START HERE.txt", "legal/TERMS.md", "legal/PRIVACY.md",
              "legal/REFUND.md", "legal/TAKEDOWN.md"]
PLACEHOLDERS = {"[SELLER NAME]": "name", "[SUPPORT EMAIL]": "email", "[YOUR SUPPORT EMAIL]": "email",
                "[REFUND DAYS]": "refund_days", "[YOUR GUMROAD LINK]": "store_url", "[DATE]": "date"}
SITES = ["site/index.html", "docs/index.html"]


def missing() -> list[str]:
    out = []
    for f in TEXT_FILES:
        t = (ROOT / f).read_text(encoding="utf-8")
        out += [f"{f}: {ph}" for ph in PLACEHOLDERS if ph in t]
    lic = (ROOT / "clipbot/license.py").read_text(encoding="utf-8")
    out += [f"clipbot/license.py: {k} product ID" for k in ("lifetime", "starter", "unlimited")
            if re.search(rf'"{k}":\s*"",', lic)]
    for f in SITES:
        p = ROOT / f
        if p.exists() and "github.com/OlatokunboAjayi/clip-studio#plans" in p.read_text(encoding="utf-8"):
            out.append(f"{f}: buy buttons still point to the setup guide")
    return out


def md_to_html(md: str, title: str) -> str:
    body = []
    for block in md.strip().split("\n\n"):
        b = html.escape(block.strip())
        b = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", b)
        b = re.sub(r"(?<![*\w])_(.+?)_(?!\w)", r"<i>\1</i>", b)
        if b.startswith("# "):
            body.append(f"<h1>{b[2:]}</h1>")
        elif b.startswith("- "):
            body.append("<ul>" + "".join(f"<li>{x[2:]}</li>" for x in b.split("\n")) + "</ul>")
        else:
            body.append(f"<p>{b}</p>")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} · Clip Studio</title><style>
body{{margin:0;background:#0B0B0E;color:#C4C4CF;font:17px/1.65 system-ui,-apple-system,'Segoe UI',sans-serif}}
main{{max-width:760px;margin:0 auto;padding:64px 24px}}h1{{color:#F3F3F5;font:400 48px/1 Impact,'Arial Narrow',sans-serif;text-transform:uppercase;margin:0 0 24px}}
b{{color:#F3F3F5}}a{{color:#F3F3F5;text-decoration-color:#FFE600}}nav{{margin-bottom:40px}}</style></head>
<body><main><nav><a href="../">← Clip Studio</a></nav>{''.join(body)}</main></body></html>"""


def apply(a) -> None:
    vals = {"name": a.name, "email": a.email, "refund_days": str(a.refund_days), "store_url": a.store_url,
            "date": dt.date.today().strftime("%B %d, %Y")}
    for f in TEXT_FILES:
        p = ROOT / f
        t = p.read_text(encoding="utf-8")
        for ph, k in PLACEHOLDERS.items():
            if vals.get(k):
                t = t.replace(ph, vals[k])
        p.write_text(t, encoding="utf-8")
    lic = ROOT / "clipbot/license.py"
    t = lic.read_text(encoding="utf-8")
    for k in ("lifetime", "starter", "unlimited"):
        v = getattr(a, f"{k}_id")
        if v:
            t = re.sub(rf'"{k}":\s*"[^"]*",', f'"{k}": "{v}",', t)
    lic.write_text(t, encoding="utf-8")
    support = ROOT / "clipbot/ui.html"
    if a.email:
        u = support.read_text(encoding="utf-8")
        u = re.sub(r'Paste it in your message to support\.', f"Email it to {html.escape(a.email)}.", u)
        support.write_text(u, encoding="utf-8")
    for f in SITES:
        p = ROOT / f
        if not p.exists():
            continue
        t = p.read_text(encoding="utf-8")
        for k in ("lifetime", "starter", "unlimited"):
            url = getattr(a, f"{k}_url")
            if url:
                t = re.sub(rf'(data-plan="{k}" href=")[^"]*"', rf'\g<1>{html.escape(url)}"', t)
        if "legal/terms.html" not in t:
            t = t.replace('<span>© 2026 Clip Studio</span>',
                          '<a href="legal/terms.html">Terms</a><a href="legal/privacy.html">Privacy</a>'
                          '<a href="legal/refund.html">Refunds</a><a href="legal/takedown.html">Copyright</a>'
                          f'<a href="mailto:{html.escape(a.email or "")}">Support</a><span>© 2026 {html.escape(a.name or "Clip Studio")}</span>')
        p.write_text(t, encoding="utf-8")
    out = ROOT / "docs/legal"
    out.mkdir(parents=True, exist_ok=True)
    for f, title in [("TERMS", "Terms"), ("PRIVACY", "Privacy"), ("REFUND", "Refunds"), ("TAKEDOWN", "Copyright")]:
        md = (ROOT / f"legal/{f}.md").read_text(encoding="utf-8")
        (out / f"{f.lower()}.html").write_text(md_to_html(md, title), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    for k in ("name", "email", "store_url", "lifetime_id", "starter_id", "unlimited_id",
              "lifetime_url", "starter_url", "unlimited_url"):
        ap.add_argument("--" + k.replace("_", "-"), dest=k, default="")
    ap.add_argument("--refund-days", type=int, default=0)
    a = ap.parse_args()
    if not a.check:
        apply(a)
    left = missing()
    print("Still missing:\n  " + "\n  ".join(left) if left else "Everything is filled in. Ready to release.")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
