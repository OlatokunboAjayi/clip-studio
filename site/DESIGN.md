# Clip Studio design system (v1)

One visual language for the sales site, the app UI (`clipbot/ui.html`) and the clips themselves. The look is the clip caption: heavy condensed type, one yellow word, near-black ground.

## Audit of the old sales page

**Elements reviewed:** 9 component types · **Issues:** 4 · **Score:** 64/100

| Category | Found | After |
|---|---|---|
| Colors | 20 hard-coded hex values, 6 near-duplicate greys (#a9a9b5, #b9b9c4, #9a9aa6, #c4c4cf, #8f8f9b, #e8e8ee) | 11 tokens |
| Font sizes | 15 px sizes (11–56) | 9-step scale |
| Radii | 9 values (9–26 px, 99) | 4 tokens |
| Spacing | Ad hoc | 4 px base scale |

Priority fixes: collapse the greys into 3 text tokens; one radius per component size; type scale; every button state written down.

## Tokens (`src/tokens.css`)

### Color
| Token | Value | Use |
|---|---|---|
| `--yellow` | #FFE600 | Brand, primary buttons, the highlighted caption word, focus ring. Never body text on dark at small sizes below 14 px bold. |
| `--on-yellow` | #111114 | Text on yellow (contrast 17.9:1) |
| `--ink-950` | #0B0B0E | Page ground, WebGL clear color |
| `--ink-900` | #121216 | Raised surface (cards) |
| `--ink-850` | #17171C | Inset surface (code, inputs) |
| `--line` | #26262E | Borders, dividers |
| `--line-strong` | #3A3A44 | Hover borders |
| `--text` | #F3F3F5 | Headings, primary text (17.6:1) |
| `--text-2` | #C4C4CF | Body copy (11.4:1) |
| `--text-3` | #9A9AA6 | Captions, meta (7.0:1) |
| `--ok` | #4ADE80 | "Posted ✓" status only |

### Type
- Display: **Anton** 400, uppercase, tracking 0.01em, line-height 0.95. Headlines and captions only.
- Text: **Inter** 400/600/800, line-height 1.55.
- Scale (px): 12 · 14 · 16 · 18 · 22 · 28 · 44 · 64 · 96 → `--fs-1` … `--fs-9`. Display sizes use `clamp()` so phones never drop under 44.
- Minimum text on phones: 14 px (meta 12 px allowed for labels only).

### Space, radius, depth, motion
- Space: 4 · 8 · 12 · 16 · 24 · 32 · 48 · 64 · 96 (`--s-1` … `--s-9`).
- Radius: `--r-sm` 8 (chips, code), `--r-md` 14 (buttons, inputs), `--r-lg` 22 (cards), `--r-pill` 999.
- Depth: no drop shadows on dark. Elevation = lighter surface + `--line` border. Glow (`--glow`) only on the featured plan and primary hover.
- Motion: `--t-fast` 150ms, `--t-base` 250ms, `--t-slow` 600ms; easing `--ease` cubic-bezier(.2,.7,.2,1). Exit faster than enter. `prefers-reduced-motion` turns off non-scroll motion.

## Components

### Button
| Variant | Use when |
|---|---|
| `primary` (yellow fill) | The one action per view: buy, get started |
| `ghost` (line border) | Secondary: see how it works, setup guide |

States: default · hover (primary: glow + 1 px lift; ghost: `--line-strong`) · active (no lift) · focus-visible (3 px yellow ring, 2 px offset) · disabled (40% opacity, no pointer). Sizes: md 48 px tall, lg 56 px. Always real `<a>` or `<button>`; min target 44×44.

### Caption headline (`.cap`)
Anton uppercase with one `<em>` word in yellow. Mirrors the clips. One highlighted word per headline, never two.

### Eyebrow (`.eyebrow`)
12 px Inter 800, tracking 0.14em, `--text-3`, optional leading yellow dot.

### Card / Feature card
`--ink-900` fill, `--line` border, `--r-lg`, 24 px padding. Title Inter 800 18 px, body `--text-2` 16 px.

### Plan card
Card plus price in Anton 64 px. `featured` variant: yellow 2 px border, yellow label chip, `--glow`. Exactly one featured plan.

### Code block (`.code`)
`--ink-850`, mono 14 px, horizontal scroll, Copy button (ghost sm) that announces "Copied" through `aria-live`.

### FAQ item
Native `<details>/<summary>`; summary is the 44 px target; chevron rotates 180° on open.

### Nav
Fixed, 64 px, transparent over the hero, `--ink-950` at 85% with blur after the first screen. Logo, 4 links, primary button. On phones links collapse; button stays.

## Do / don't
| Do | Don't |
|---|---|
| One yellow thing per view | Yellow body text or yellow borders on every card |
| Uppercase Anton for headlines only | Anton for paragraphs or buttons |
| Real copy with numbers ("15 to 45 second clips") | Hype words with no facts |
| Show platform names as text | Use TikTok/YouTube/Instagram logos (their marks) |
