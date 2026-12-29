#!/usr/bin/env python3
"""Render dual light/dark editorial SVG plates for the GitHub profile README.

Outputs (and NEVER modifies README.md):
    cards/hero-dark.svg       (880 x 272)
    cards/hero-light.svg      (880 x 272)
    cards/telemetry-dark.svg  (880 x 236)
    cards/telemetry-light.svg (880 x 236)

Usage:
    python scripts/render_cards.py             # animated plates
    STATIC=1 python scripts/render_cards.py    # static final frame

Needs: pip install fonttools
Reads: data/profile.json
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "profile.json"
OUT_DIR = ROOT / "cards"
FONT_DIR = ROOT / "fonts"
CACHE_DIR = ROOT / ".fontcache"
STATIC = os.environ.get("STATIC") == "1"

WIDTH = 880
HERO_H = 272
TELE_H = 236

PROFILE = {
    "location": "KERALA, INDIA  /  UTC+05:30",
    "status": "OPEN FOR FREELANCE & OSS",
    "name": "Riokishan EA",
    "handle": "@riokishanea",
    "headline": "Full-stack web developer, UI/UX designer & CS undergrad.",
    "subline": "Building fast Next.js & TypeScript apps — exploring core systems & open source.",
    "columns": [
        ("PRIMARY STACK", "Next.js · TypeScript · Tailwind · Postgres"),
        ("CURRENT FOCUS", "B.Tech CS (Sem 4) · LMS SaaS · GSoC"),
        ("DISCIPLINE", "Full-Stack & Design Engineering"),
    ],
}

THEMES = {
    "dark": {
        "card": "#0d1117",
        "surface": "#161b22",
        "border": "#283141",
        "borderSoft": "#1c2330",
        "text": "#f0f6fc",
        "muted": "#9aa7b8",
        "faint": "#6e7b8f",
        "cobalt": "#5878ff",
        "aqua": "#4fd1c0",
        "barMuted": "#2c3e68",
        "barZero": "#212836",
        "ok": "#3ddc97",
        "pillBg": "#131b2b",
        "pillBorder": "#263554",
        "dotGrid": "#334155",
        "dotOpacity": 0.24,
        "glowOpacity": 0.09,
    },
    "light": {
        "card": "#ffffff",
        "surface": "#f6f8fc",
        "border": "#d4dce9",
        "borderSoft": "#e7edf6",
        "text": "#111a3a",
        "muted": "#52607c",
        "faint": "#7b88a1",
        "cobalt": "#3552df",
        "aqua": "#16a094",
        "barMuted": "#9cb0f2",
        "barZero": "#e2e8f2",
        "ok": "#149c66",
        "pillBg": "#eef2ff",
        "pillBorder": "#c7d4fb",
        "dotGrid": "#cbd5e1",
        "dotOpacity": 0.45,
        "glowOpacity": 0.07,
    },
}

# Normalize language dot colors slightly for legibility on dark/light surfaces
LANG_COLOR_OVERRIDES = {
    "dark": {
        "TypeScript": "#5878ff",
        "JavaScript": "#f1d45b",
        "Python": "#4fd1c0",
        "HTML": "#f06a4b",
        "CSS": "#a78bfa",
        "Java": "#e08e55",
    },
    "light": {
        "TypeScript": "#3552df",
        "JavaScript": "#d4a72c",
        "Python": "#16a094",
        "HTML": "#e34c26",
        "CSS": "#7c3aed",
        "Java": "#c25e1a",
    },
}

FONTS = {
    "disp": ("Inter.ttf", "RioSans", 800, {"wght": 800, "opsz": 32}),
    "sansm": ("Inter.ttf", "RioSans", 600, {"wght": 600, "opsz": 14}),
    "sans": ("Inter.ttf", "RioSans", 400, {"wght": 400, "opsz": 14}),
    "mono": ("JetBrainsMono.ttf", "RioMono", 400, {"wght": 400}),
    "monom": ("JetBrainsMono.ttf", "RioMono", 600, {"wght": 600}),
}
FALLBACK = {
    "RioSans": "Inter,system-ui,-apple-system,'Segoe UI',sans-serif",
    "RioMono": "'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,monospace",
}

CSS_ANIM = """
@keyframes fadeIn{from{opacity:0}to{opacity:1}}
@keyframes riseIn{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
@keyframes barGrow{from{transform:scaleY(0)}to{transform:scaleY(1)}}
@keyframes barSlide{from{transform:scaleX(0)}to{transform:scaleX(1)}}
.a{animation-fill-mode:both;animation-timing-function:cubic-bezier(.22,1,.36,1)}
.fade{animation-name:fadeIn;animation-duration:.55s}
.rise{animation-name:riseIn;animation-duration:.6s}
.grow{transform-box:fill-box;transform-origin:bottom;animation-name:barGrow;animation-duration:.65s}
.slide{transform-box:fill-box;transform-origin:left;animation-name:barSlide;animation-duration:.75s}
@media (prefers-reduced-motion:reduce){
  .a{animation:none!important;opacity:1!important;transform:none!important}
  .live{display:none!important}
}
"""


# --------------------------------------------------------------------------- #
# Font instancing, measuring & subsetting
# --------------------------------------------------------------------------- #
class Font:
    def __init__(self, key: str):
        fname, self.family, self.weight, axes = FONTS[key]
        self.key = key
        src = FONT_DIR / fname
        if not src.exists():
            sys.exit(f"Missing bundled font: {src}")
        CACHE_DIR.mkdir(exist_ok=True)
        self.path = CACHE_DIR / f"{key}.ttf"
        if not self.path.exists() or self.path.stat().st_mtime < src.stat().st_mtime:
            tt = TTFont(src)
            if "fvar" in tt:
                have = [a.axisTag for a in tt["fvar"].axes]
                tt = instancer.instantiateVariableFont(
                    tt, {t: axes[t] for t in have if t in axes}, inplace=False
                )
            tt.save(self.path)
        tt = TTFont(self.path)
        self.upm = tt["head"].unitsPerEm
        self.cmap = tt.getBestCmap()
        self.hmtx = tt["hmtx"]

    def width(self, text: str, size: float, spacing: float = 0.0) -> float:
        total = 0.0
        for ch in text:
            g = self.cmap.get(ord(ch))
            if g is None:
                print(f"warning: {ch!r} (U+{ord(ch):04X}) missing in {self.key}", file=sys.stderr)
                g = ".notdef"
            total += self.hmtx[g][0]
        px = total * size / self.upm
        if spacing and len(text) > 1:
            px += spacing * (len(text) - 1)
        return px

    def woff_b64(self, chars: set[str]) -> str:
        text = "".join(sorted(chars | {" "}))
        tag = hashlib.sha1((self.key + text).encode("utf-8")).hexdigest()[:12]
        out = CACHE_DIR / f"{self.key}-{tag}.woff"
        if not out.exists():
            txt = CACHE_DIR / f"{tag}.txt"
            txt.write_text(text, encoding="utf-8")
            tool = shutil.which("pyftsubset")
            cmd = [tool] if tool else [sys.executable, "-m", "fontTools.subset"]
            cmd += [
                str(self.path),
                f"--text-file={txt}",
                f"--output-file={out}",
                "--flavor=woff",
                "--no-hinting",
                "--layout-features=kern,liga,ccmp,locl,mark,mkmk,tnum",
            ]
            subprocess.run(cmd, check=True)
        return base64.b64encode(out.read_bytes()).decode("ascii")


_FONTS: dict[str, Font] = {}


def get_font(key: str) -> Font:
    if key not in _FONTS:
        _FONTS[key] = Font(key)
    return _FONTS[key]


# --------------------------------------------------------------------------- #
# SVG builder
# --------------------------------------------------------------------------- #
class Card:
    def __init__(self, width: int, height: int, label: str, theme: str):
        self.w = width
        self.h = height
        self.label = label
        self.theme = theme
        self.t = THEMES[theme]
        self.defs: list[str] = []
        self.parts: list[str] = []
        self.used: dict[str, set[str]] = {}

    def add(self, s: str) -> None:
        self.parts.append(s)

    def add_def(self, s: str) -> None:
        self.defs.append(s)

    def text(
        self,
        x: float,
        y: float,
        s: str,
        key: str = "sans",
        size: float = 14,
        fill: str | None = None,
        anchor: str | None = None,
        spacing: float | None = None,
    ) -> str:
        self.used.setdefault(key, set()).update(s)
        attrs = [
            f'x="{x:.1f}"',
            f'y="{y:.1f}"',
            f'class="f-{key}"',
            f'font-size="{size}"',
            f'fill="{fill or self.t["text"]}"',
        ]
        if anchor:
            attrs.append(f'text-anchor="{anchor}"')
        if spacing is not None:
            attrs.append(f'letter-spacing="{spacing}"')
        return f'<text {" ".join(attrs)}>{escape(s)}</text>'

    @staticmethod
    def anim(kind: str, delay: float, inner: str, dur: float | None = None) -> str:
        if STATIC:
            return inner
        d_str = f";animation-duration:{dur:.2f}s" if dur else ""
        return f'<g class="a {kind}" style="animation-delay:{delay:.2f}s{d_str}">{inner}</g>'

    @staticmethod
    def live(inner: str) -> str:
        return "" if STATIC else f'<g class="live">{inner}</g>'

    def render(self) -> str:
        faces: list[str] = []
        classes: list[str] = []
        for key, chars in sorted(self.used.items()):
            f = get_font(key)
            faces.append(
                f"@font-face{{font-family:'{f.family}';font-weight:{f.weight};font-style:normal;"
                f"src:url(data:font/woff;base64,{f.woff_b64(chars)}) format('woff')}}"
            )
            classes.append(
                f".f-{key}{{font-family:'{f.family}',{FALLBACK[f.family]};font-weight:{f.weight}}}"
            )
        css = "".join(faces) + "".join(classes) + ("" if STATIC else CSS_ANIM)
        title = escape(self.label)
        aria = escape(self.label, {'"': "&quot;"})
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{aria}">'
            f"<title>{title}</title>"
            f"<defs><style>{css}</style>{''.join(self.defs)}</defs>"
            f"{''.join(self.parts)}"
            f"</svg>\n"
        )


# --------------------------------------------------------------------------- #
# Data helpers
# --------------------------------------------------------------------------- #
def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    return total // 12, (total % 12) + 1


def compute_stats(data: dict) -> dict:
    days: dict[dt.date, int] = {}
    for week in data.get("weeks") or []:
        for d in week.get("contributionDays") or []:
            ds = d.get("date")
            if ds:
                days[dt.date.fromisoformat(ds[:10])] = int(d.get("contributionCount") or 0)

    if not days:
        sys.exit("No contribution days found in data/profile.json.")

    ordered_dates = sorted(days)
    latest = ordered_dates[-1]

    # Last 12 calendar months ending with latest date's month
    months = []
    for offset in range(-11, 1):
        y, m = shift_month(latest.year, latest.month, offset)
        total = sum(c for dt_k, c in days.items() if dt_k.year == y and dt_k.month == m)
        label = dt.date(y, m, 1).strftime("%b")
        months.append({"label": label, "year": y, "month": m, "count": total})

    active_days = sum(1 for c in days.values() if c > 0)

    # Peak day (most recent tie-breaker)
    peak_date = max(ordered_dates, key=lambda d: (days[d], d))
    peak_count = days[peak_date]
    peak_fmt = f"{peak_date.day} {peak_date.strftime('%b')}"

    # Longest streak
    best_streak = 0
    running = 0
    prev: dt.date | None = None
    for d in ordered_dates:
        if days[d] > 0:
            if prev is not None and (d - prev).days == 1:
                running += 1
            else:
                running = 1
            if running > best_streak:
                best_streak = running
        else:
            running = 0
        prev = d

    # Current streak (allowing today to be 0 if yesterday was active)
    cur_streak = 0
    cursor = latest
    if days.get(cursor, 0) == 0:
        cursor = latest - dt.timedelta(days=1)
    while days.get(cursor, 0) > 0:
        cur_streak += 1
        cursor -= dt.timedelta(days=1)

    gen_raw = data.get("generatedAt") or ""
    if gen_raw:
        gen_dt = dt.datetime.fromisoformat(gen_raw.replace("Z", "+00:00"))
        updated_str = gen_dt.strftime("%b %d, %Y").upper()
    else:
        updated_str = latest.strftime("%b %d, %Y").upper()

    return {
        "total": int(data.get("total") or sum(days.values())),
        "months": months,
        "active_days": active_days,
        "peak_count": peak_count,
        "peak_fmt": peak_fmt,
        "best_streak": best_streak,
        "cur_streak": cur_streak,
        "public_repo_count": int(data.get("publicRepoCount") or 0),
        "languages": data.get("languages") or [],
        "updated_str": updated_str,
    }


# --------------------------------------------------------------------------- #
# Plate 1: Hero (880 x 272)
# --------------------------------------------------------------------------- #
def build_hero(theme: str) -> str:
    label = (
        f"{PROFILE['name']} ({PROFILE['handle']}). "
        f"{PROFILE['headline']} {PROFILE['subline']}"
    )
    c = Card(WIDTH, HERO_H, label, theme)
    t = c.t

    # Defs: frame clip, top gradient bar, subtle radial ambient tint, dot fade mask
    c.add_def(f'<clipPath id="hc"><rect x="0" y="0" width="{WIDTH}" height="{HERO_H}" rx="14"/></clipPath>')
    c.add_def(
        f'<linearGradient id="accent" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0%" stop-color="{t["cobalt"]}"/>'
        f'<stop offset="68%" stop-color="{t["cobalt"]}"/>'
        f'<stop offset="100%" stop-color="{t["aqua"]}"/>'
        f'</linearGradient>'
    )
    c.add_def(
        f'<radialGradient id="glow" cx="84%" cy="14%" r="48%">'
        f'<stop offset="0%" stop-color="{t["cobalt"]}" stop-opacity="{t["glowOpacity"]}"/>'
        f'<stop offset="55%" stop-color="{t["aqua"]}" stop-opacity="{t["glowOpacity"] * 0.45:.3f}"/>'
        f'<stop offset="100%" stop-color="{t["card"]}" stop-opacity="0"/>'
        f'</radialGradient>'
    )
    c.add_def(
        f'<pattern id="dots" width="18" height="18" patternUnits="userSpaceOnUse">'
        f'<circle cx="9" cy="9" r="1.15" fill="{t["dotGrid"]}" opacity="{t["dotOpacity"]}"/>'
        f'</pattern>'
    )
    c.add_def(
        f'<radialGradient id="dotMaskGrad" cx="88%" cy="18%" r="42%">'
        f'<stop offset="0%" stop-color="#ffffff" stop-opacity="1"/>'
        f'<stop offset="62%" stop-color="#ffffff" stop-opacity="0.35"/>'
        f'<stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>'
        f'</radialGradient>'
    )
    c.add_def(
        f'<mask id="dotMask"><rect x="0" y="0" width="{WIDTH}" height="{HERO_H}" fill="url(#dotMaskGrad)"/></mask>'
    )

    # Background + clipped ambient layers + top gradient hairline
    c.add(f'<g clip-path="url(#hc)">')
    c.add(f'<rect x="0" y="0" width="{WIDTH}" height="{HERO_H}" fill="{t["card"]}"/>')
    c.add(f'<rect x="0" y="0" width="{WIDTH}" height="{HERO_H}" fill="url(#glow)"/>')
    c.add(
        f'<rect x="470" y="0" width="{WIDTH - 470}" height="186" '
        f'fill="url(#dots)" mask="url(#dotMask)"/>'
    )
    c.add(f'<rect x="0" y="0" width="{WIDTH}" height="3" fill="url(#accent)"/>')
    c.add("</g>")

    # Crisp outer border
    c.add(
        f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{HERO_H - 1}" rx="14" '
        f'fill="none" stroke="{t["border"]}"/>'
    )

    # Top bar: location left + availability pill right
    loc_text = c.text(34, 41, PROFILE["location"], "monom", 10.5, t["faint"], spacing=1.1)

    status_txt = PROFILE["status"]
    status_w = get_font("monom").width(status_txt, 9.8, spacing=0.8)
    pill_pad_l = 24
    pill_pad_r = 12
    pill_w = round(pill_pad_l + status_w + pill_pad_r, 1)
    pill_h = 24
    pill_x = 846 - pill_w
    pill_y = 25

    dot_cx = pill_x + 12
    dot_cy = pill_y + pill_h / 2
    dot_static = f'<circle cx="{dot_cx:.1f}" cy="{dot_cy:.1f}" r="3.2" fill="{t["ok"]}"/>'
    dot_pulse = c.live(
        f'<circle cx="{dot_cx:.1f}" cy="{dot_cy:.1f}" r="3.2" fill="{t["ok"]}" opacity="0.5">'
        f'<animate attributeName="r" values="3.2;6.8;3.2" dur="2.6s" repeatCount="indefinite"/>'
        f'<animate attributeName="opacity" values="0.55;0;0.55" dur="2.6s" repeatCount="indefinite"/>'
        f"</circle>"
    )
    pill = (
        f'<rect x="{pill_x:.1f}" y="{pill_y:.1f}" width="{pill_w:.1f}" height="{pill_h}" rx="12" '
        f'fill="{t["pillBg"]}" stroke="{t["pillBorder"]}"/>'
        f"{dot_pulse}{dot_static}"
        f'{c.text(pill_x + pill_pad_l, 40.5, status_txt, "monom", 9.8, t["text"], spacing=0.8)}'
    )
    c.add(c.anim("fade", 0.02, loc_text + pill))

    # Masthead
    name_w = get_font("disp").width(PROFILE["name"], 40, spacing=-1.2)
    name_svg = c.text(34, 104, PROFILE["name"], "disp", 40, t["text"], spacing=-1.2)
    handle_svg = c.text(34 + name_w + 14, 104, PROFILE["handle"], "mono", 15, t["cobalt"])
    c.add(c.anim("rise", 0.08, name_svg + handle_svg))

    headline_svg = c.text(34, 136, PROFILE["headline"], "sansm", 15.5, t["text"])
    subline_svg = c.text(34, 160, PROFILE["subline"], "sans", 14.5, t["muted"])
    c.add(c.anim("rise", 0.16, headline_svg + subline_svg))

    # Horizontal hairline divider
    c.add(f'<line x1="34" y1="186" x2="846" y2="186" stroke="{t["borderSoft"]}"/>')

    # 3-column Swiss metadata footer
    col_xs = [34, 332, 612]
    max_ws = [262, 246, 234]
    c.add(f'<line x1="312" y1="201" x2="312" y2="245" stroke="{t["borderSoft"]}"/>')
    c.add(f'<line x1="592" y1="201" x2="592" y2="245" stroke="{t["borderSoft"]}"/>')

    footer_items = []
    for (eyebrow, val), x, max_w in zip(PROFILE["columns"], col_xs, max_ws):
        vw = get_font("sansm").width(val, 12.8)
        if vw > max_w:
            print(f"warning: hero column '{eyebrow}' width {vw:.1f}px exceeds {max_w}px", file=sys.stderr)
        footer_items.append(c.text(x, 214, eyebrow, "monom", 9.8, t["faint"], spacing=1.0))
        footer_items.append(c.text(x, 237, val, "sansm", 12.8, t["text"]))
    c.add(c.anim("rise", 0.24, "".join(footer_items)))

    return c.render()


# --------------------------------------------------------------------------- #
# Plate 2: Live Telemetry (880 x 236)
# --------------------------------------------------------------------------- #
def build_telemetry(theme: str, stats: dict) -> str:
    months = stats["months"]
    peak_month = max(months, key=lambda m: m["count"])
    streak_label = "CURRENT STREAK" if stats["cur_streak"] >= 3 else "LONGEST STREAK"
    streak_val = stats["cur_streak"] if stats["cur_streak"] >= 3 else stats["best_streak"]

    label = (
        f"GitHub telemetry: {stats['total']} contributions in the last 12 months. "
        f"Active {stats['active_days']} days, busiest day {stats['peak_count']} on {stats['peak_fmt']}, "
        f"{streak_label.lower()} {streak_val} days. "
        f"Public repositories: {stats['public_repo_count']}."
    )
    c = Card(WIDTH, TELE_H, label, theme)
    t = c.t

    # Defs: bar vertical gradient + language bar rounded clip
    c.add_def(
        f'<linearGradient id="peakBar" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{t["aqua"]}"/>'
        f'<stop offset="100%" stop-color="{t["cobalt"]}"/>'
        f'</linearGradient>'
    )
    c.add_def(
        '<clipPath id="langClip"><rect x="562" y="56" width="284" height="9" rx="4.5"/></clipPath>'
    )

    # Outer frame + center vertical divider
    c.add(
        f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{TELE_H - 1}" rx="14" '
        f'fill="{t["card"]}" stroke="{t["border"]}"/>'
    )
    c.add(f'<line x1="534" y1="22" x2="534" y2="{TELE_H - 22}" stroke="{t["borderSoft"]}"/>')

    # --- Left Panel: 12-Month Contribution Rhythm ---
    left_hdr = c.text(34, 38, "CONTRIBUTION RHYTHM · 12M", "monom", 10.2, t["faint"], spacing=1.0)
    total_lbl = f"{stats['total']} contributions"
    total_w = get_font("monom").width(total_lbl, 10.2)
    tp_w = round(total_w + 18, 1)
    tp_x = 506 - tp_w
    total_pill = (
        f'<rect x="{tp_x:.1f}" y="23" width="{tp_w:.1f}" height="21" rx="10.5" '
        f'fill="{t["pillBg"]}" stroke="{t["pillBorder"]}"/>'
        f'{c.text(tp_x + 9, 37, total_lbl, "monom", 10.2, t["cobalt"])}'
    )
    c.add(c.anim("fade", 0.04, left_hdr + total_pill))

    # Chart geometry
    chart_top = 72.0
    baseline = 150.0
    max_bar_h = baseline - chart_top
    mid_y = chart_top + max_bar_h * 0.5
    bar_w = 27.0
    gap = 13.0  # 12*27 + 11*13 = 324 + 143 = 467 -> starts at x=36.5 in [34, 506]
    start_x = 36.5

    # Horizontal dashed gridlines
    c.add(
        f'<line x1="34" y1="{chart_top:.1f}" x2="506" y2="{chart_top:.1f}" '
        f'stroke="{t["borderSoft"]}" stroke-dasharray="2 3"/>'
        f'<line x1="34" y1="{mid_y:.1f}" x2="506" y2="{mid_y:.1f}" '
        f'stroke="{t["borderSoft"]}" stroke-dasharray="2 3"/>'
        f'<line x1="34" y1="{baseline:.1f}" x2="506" y2="{baseline:.1f}" '
        f'stroke="{t["borderSoft"]}"/>'
    )

    max_count = max((m["count"] for m in months), default=1) or 1
    peak_idx = next(
        (i for i in range(len(months) - 1, -1, -1) if months[i]["count"] == max_count),
        len(months) - 1,
    )

    bar_parts: list[str] = []
    label_parts: list[str] = []
    for i, m in enumerate(months):
        bx = start_x + i * (bar_w + gap)
        cx = bx + bar_w / 2
        count = m["count"]
        is_peak = i == peak_idx and count > 0

        if count <= 0:
            bar_el = (
                f'<rect x="{bx:.1f}" y="{baseline - 3:.1f}" width="{bar_w:.1f}" height="3" '
                f'rx="1.5" fill="{t["barZero"]}"/>'
            )
            bar_parts.append(bar_el)
        else:
            bh = max(6.0, (count / max_count) * max_bar_h)
            by = baseline - bh
            fill = "url(#peakBar)" if is_peak else t["barMuted"]
            bar_el = (
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" '
                f'rx="4" fill="{fill}"/>'
            )
            bar_parts.append(c.anim("grow", 0.08 + i * 0.03, bar_el))
            if is_peak:
                pk_txt = c.text(cx, by - 7, str(count), "monom", 10.0, t["cobalt"], anchor="middle")
                bar_parts.append(c.anim("fade", 0.48, pk_txt))

        lbl_fill = t["text"] if is_peak else t["faint"]
        lbl_key = "monom" if is_peak else "mono"
        label_parts.append(c.text(cx, 166, m["label"], lbl_key, 9.8, lbl_fill, anchor="middle"))

    c.add("".join(bar_parts))
    c.add("".join(label_parts))

    # Divider + 3 KPI readouts
    c.add(f'<line x1="34" y1="180" x2="506" y2="180" stroke="{t["borderSoft"]}"/>')
    kpis = [
        (34, "ACTIVE DAYS", f"{stats['active_days']}d"),
        (196, "BUSIEST DAY", f"{stats['peak_count']} ({stats['peak_fmt']})"),
        (378, streak_label, f"{streak_val}d"),
    ]
    kpi_svg = []
    for kx, klbl, kval in kpis:
        kpi_svg.append(c.text(kx, 199, klbl, "monom", 9.3, t["faint"], spacing=0.8))
        kpi_svg.append(c.text(kx, 217, kval, "monom", 12.6, t["text"]))
    c.add(c.anim("rise", 0.22, "".join(kpi_svg)))

    # --- Right Panel: Public Language Mix ---
    right_hdr = (
        c.text(562, 38, "LANGUAGE MIX", "monom", 10.2, t["faint"], spacing=1.0)
        + c.text(846, 38, f"{stats['public_repo_count']} repos", "mono", 10.2, t["muted"], anchor="end")
    )
    c.add(c.anim("fade", 0.06, right_hdr))

    langs = stats["languages"]
    # Build top 5 display rows; fold anything past 5 into "Other" if meaningful
    display_langs: list[dict] = []
    if len(langs) <= 5:
        display_langs = list(langs)
    else:
        display_langs = list(langs[:4])
        rest_bytes = sum(l.get("bytes", 0) for l in langs[4:])
        total_bytes = sum(l.get("bytes", 0) for l in langs) or 1
        rest_pct = round((rest_bytes / total_bytes) * 100.0, 1)
        if rest_pct > 0:
            display_langs.append({"name": "Other", "color": "#8b949e", "bytes": rest_bytes, "pct": rest_pct})

    def lang_color(item: dict) -> str:
        return LANG_COLOR_OVERRIDES[theme].get(item["name"], item.get("color") or t["muted"])

    # Segmented proportional bar
    bar_total_w = 284.0
    seg_gap = 2.0
    n_segs = len(display_langs)
    if n_segs > 0:
        pct_sum = sum(l["pct"] for l in display_langs) or 100.0
        usable_w = bar_total_w - seg_gap * max(0, n_segs - 1)
        segs = []
        cursor_x = 562.0
        for idx, item in enumerate(display_langs):
            if idx == n_segs - 1:
                sw = max(2.0, (562.0 + bar_total_w) - cursor_x)
            else:
                sw = max(4.0, usable_w * (item["pct"] / pct_sum))
            segs.append(
                f'<rect x="{cursor_x:.1f}" y="56" width="{sw:.1f}" height="9" fill="{lang_color(item)}"/>'
            )
            cursor_x += sw + seg_gap
        bar_group = f'<g clip-path="url(#langClip)">{"".join(segs)}</g>'
        c.add(c.anim("slide", 0.14, bar_group))
    else:
        c.add(f'<rect x="562" y="56" width="{bar_total_w:.1f}" height="9" rx="4.5" fill="{t["barZero"]}"/>')

    # Language legend rows
    row_ys = [90, 112, 134, 156, 178]
    rows_svg = []
    for idx, item in enumerate(display_langs[:5]):
        ry = row_ys[idx]
        col = lang_color(item)
        rows_svg.append(
            f'<rect x="562" y="{ry - 8}" width="8" height="8" rx="2.5" fill="{col}"/>'
            + c.text(578, ry, item["name"], "sansm", 12.0, t["text"])
            + c.text(846, ry, f"{item['pct']:.1f}%", "mono", 11.4, t["muted"], anchor="end")
        )
    c.add(c.anim("rise", 0.2, "".join(rows_svg)))

    # Divider + footer timestamp
    c.add(f'<line x1="562" y1="194" x2="846" y2="194" stroke="{t["borderSoft"]}"/>')
    footer = (
        c.text(562, 214, f"UPDATED {stats['updated_str']}", "mono", 9.3, t["faint"], spacing=0.5)
        + c.text(846, 214, "DAILY ACTIONS SYNC", "mono", 9.3, t["faint"], anchor="end", spacing=0.5)
    )
    c.add(c.anim("fade", 0.3, footer))

    return c.render()


def main() -> None:
    if not DATA_FILE.exists():
        sys.exit(f"Missing {DATA_FILE}. Run scripts/fetch_data.py first.")
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    stats = compute_stats(data)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    outputs = {
        "hero-dark.svg": build_hero("dark"),
        "hero-light.svg": build_hero("light"),
        "telemetry-dark.svg": build_telemetry("dark", stats),
        "telemetry-light.svg": build_telemetry("light", stats),
    }
    for fname, content in outputs.items():
        path = OUT_DIR / fname
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path} ({len(content.encode('utf-8')) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
