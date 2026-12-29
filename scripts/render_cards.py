#!/usr/bin/env python3
"""Render borderless dual light/dark Swiss Editorial Monograph SVG plates.

Concept: "Monograph — Edition 04" (Thinking Through Computers)

Outputs (and NEVER modifies README.md):
    cards/masthead-dark.svg        (880 x 310)
    cards/masthead-light.svg       (880 x 310)
    cards/section-work-dark.svg    (880 x 56)
    cards/section-work-light.svg   (880 x 56)
    cards/section-rhythm-dark.svg  (880 x 56)
    cards/section-rhythm-light.svg (880 x 56)
    cards/seismograph-dark.svg     (880 x 408)
    cards/seismograph-light.svg    (880 x 408)
    cards/section-field-dark.svg   (880 x 56)
    cards/section-field-light.svg  (880 x 56)

Usage:
    python scripts/render_cards.py             # animated plates
    STATIC=1 python scripts/render_cards.py    # static final frame (zero opacity:0)

Needs: pip install fonttools
Reads: data/profile.json
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

# --------------------------------------------------------------------------- #
# Configuration & Design Tokens
# --------------------------------------------------------------------------- #
ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "profile.json"
OUT_DIR = ROOT / "cards"
FONT_DIR = ROOT / "fonts"
CACHE_DIR = ROOT / ".fontcache"
STATIC = os.environ.get("STATIC") == "1"

WIDTH = 880
MASTHEAD_H = 310
SECTION_H = 56
SEISMO_H = 408

# Borderless canvas-blended tokens (all text accents WCAG AA >= 4.6:1)
THEMES = {
    "dark": {
        "canvas": "#0d1117",
        "ink": "#f0f4fa",
        "ink2": "#b4bfd0",
        "faint": "#7d8ba1",
        "cobalt": "#6f8cff",
        "aqua": "#4fd1c0",
        "vermilion": "#f27059",
        "slateWarm": "#d4a373",
        "mist": "#8fa3bf",
        "rule": "#262f3d",
        "ruleStrong": "#3f4b5e",
        "otherBar": "#5a6880",
        "areaTop": 0.22,
    },
    "light": {
        "canvas": "#ffffff",
        "ink": "#0f1629",
        "ink2": "#3d485f",
        "faint": "#64708a",
        "cobalt": "#2845d6",
        "aqua": "#0f766e",
        "vermilion": "#c2412d",
        "slateWarm": "#9a6b3d",
        "mist": "#5f728f",
        "rule": "#d7dde8",
        "ruleStrong": "#b6c0d0",
        "otherBar": "#9aa6ba",
        "areaTop": 0.14,
    },
}

LANG_TOKEN_MAP = {
    "TypeScript": "cobalt",
    "Python": "aqua",
    "HTML": "vermilion",
    "Java": "slateWarm",
    "CSS": "mist",
}

# Self-hosted fonts inside fonts/
# Tuple: (filename, css_family, weight, style, var_axes)
FONTS = {
    "disp": ("Inter.ttf", "RioDisp", 800, "normal", {"wght": 800, "opsz": 32}),
    "disp700": ("Inter.ttf", "RioDisp", 700, "normal", {"wght": 700, "opsz": 32}),
    "serifd": (
        "RobotoSerifItalic-Display.ttf",
        "RioSerifD",
        400,
        "italic",
        {},
    ),
    "serift": (
        "RobotoSerifItalic-Text.ttf",
        "RioSerifT",
        400,
        "italic",
        {},
    ),
    "sansm": ("Inter.ttf", "RioSans", 600, "normal", {"wght": 600, "opsz": 14}),
    "mono": ("JetBrainsMono.ttf", "RioMono", 400, "normal", {"wght": 400}),
    "monom": ("JetBrainsMono.ttf", "RioMono", 500, "normal", {"wght": 500}),
}

FALLBACK = {
    "RioDisp": "Inter,system-ui,-apple-system,'Segoe UI',sans-serif",
    "RioSerifD": "Georgia,'Times New Roman',serif",
    "RioSerifT": "Georgia,'Times New Roman',serif",
    "RioSans": "Inter,system-ui,-apple-system,'Segoe UI',sans-serif",
    "RioMono": "'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,monospace",
}

CSS_ANIM = """
@keyframes fadeIn{from{opacity:0}to{opacity:1}}
@keyframes riseIn{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes ruleDraw{from{transform:scaleX(0)}to{transform:scaleX(1)}}
@keyframes pathDraw{to{stroke-dashoffset:0}}
.a{animation-fill-mode:both;animation-timing-function:cubic-bezier(.22,1,.36,1)}
.fade{animation-name:fadeIn;animation-duration:.55s}
.rise{animation-name:riseIn;animation-duration:.68s}
.rule{transform-box:fill-box;transform-origin:left;animation-name:ruleDraw;animation-duration:.65s}
.wipe{transform-box:fill-box;transform-origin:left;animation-name:ruleDraw;animation-duration:.85s}
.draw{animation-name:pathDraw;animation-duration:1.45s;animation-timing-function:cubic-bezier(.22,1,.36,1);animation-fill-mode:both}
@media (prefers-reduced-motion:reduce){
  .a,.draw{animation:none!important;opacity:1!important;transform:none!important;stroke-dashoffset:0!important}
  .live{display:none!important}
}
"""


# --------------------------------------------------------------------------- #
# Font instancing, measuring & subsetting
# --------------------------------------------------------------------------- #
class Font:
    def __init__(self, key: str):
        fname, self.family, self.weight, self.style, axes = FONTS[key]
        self.key = key
        src = FONT_DIR / fname
        if not src.exists():
            sys.exit(f"Missing bundled font: {src}")
        CACHE_DIR.mkdir(exist_ok=True)
        self.path = CACHE_DIR / f"{key}.ttf"
        if not self.path.exists() or self.path.stat().st_mtime < src.stat().st_mtime:
            tt = TTFont(src)
            if "fvar" in tt and axes:
                have = [a.axisTag for a in tt["fvar"].axes]
                wanted = {t: axes[t] for t in have if t in axes}
                if wanted:
                    tt = instancer.instantiateVariableFont(tt, wanted, inplace=False)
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
                print(
                    f"warning: {ch!r} (U+{ord(ch):04X}) missing in {self.key}",
                    file=sys.stderr,
                )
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
# SVG Plate Builder
# --------------------------------------------------------------------------- #
class Plate:
    def __init__(self, width: int, height: int, label: str, theme: str):
        self.w = width
        self.h = height
        self.label = label
        self.theme = theme
        self.t = THEMES[theme]
        self.defs: list[str] = []
        self.parts: list[str] = []
        self.used: dict[str, set[str]] = {}
        # Full borderless seamless canvas bleed (rx="0", no stroke)
        self.add(f'<rect x="0" y="0" width="{width}" height="{height}" fill="{self.t["canvas"]}"/>')

    def add(self, s: str) -> None:
        self.parts.append(s)

    def add_def(self, s: str) -> None:
        self.defs.append(s)

    def text(
        self,
        x: float,
        y: float,
        s: str,
        key: str = "sansm",
        size: float = 14,
        fill: str | None = None,
        anchor: str | None = None,
        spacing: float | None = None,
    ) -> str:
        # Check glyph coverage early so zero tofu boxes ever slip through
        f = get_font(key)
        for ch in s:
            if ord(ch) not in f.cmap:
                print(
                    f"warning: glyph {ch!r} (U+{ord(ch):04X}) missing in {key} ({self.theme})",
                    file=sys.stderr,
                )
        self.used.setdefault(key, set()).update(s)
        attrs = [
            f'x="{x:.1f}"',
            f'y="{y:.1f}"',
            f'class="f-{key}"',
            f'font-size="{size}"',
            f'fill="{fill or self.t["ink"]}"',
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
                f"@font-face{{font-family:'{f.family}';font-weight:{f.weight};"
                f"font-style:{f.style};"
                f"src:url(data:font/woff;base64,{f.woff_b64(chars)}) format('woff')}}"
            )
            classes.append(
                f".f-{key}{{font-family:'{f.family}',{FALLBACK[f.family]};"
                f"font-weight:{f.weight};font-style:{f.style}}}"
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
# Data processing & Monotone Cubic Spline (Fritsch-Carlson)
# --------------------------------------------------------------------------- #
def compute_stats(data: dict) -> dict:
    raw_weeks = data.get("weeks") or []
    if not raw_weeks:
        sys.exit("No contribution weeks found in data/profile.json.")

    weeks: list[dict] = []
    all_days: list[tuple[dt.date, int, int, int]] = []
    month_day_counts: dict[tuple[int, int], int] = {}

    for wi, w in enumerate(raw_weeks):
        days_list = []
        w_sum = 0
        for di, d in enumerate(w.get("contributionDays") or []):
            ds = d.get("date")
            if not ds:
                continue
            date_obj = dt.date.fromisoformat(ds[:10])
            cnt = int(d.get("contributionCount") or 0)
            w_sum += cnt
            days_list.append((date_obj, cnt, di))
            all_days.append((date_obj, cnt, wi, di))
            ym = (date_obj.year, date_obj.month)
            month_day_counts[ym] = month_day_counts.get(ym, 0) + 1
        weeks.append({"idx": wi, "sum": w_sum, "days": days_list})

    if not all_days:
        sys.exit("No contribution days found in data/profile.json.")

    total = int(data.get("total") or sum(c for _, c, _, _ in all_days))
    active_days = sum(1 for _, c, _, _ in all_days if c > 0)
    active_weeks = sum(1 for w in weeks if w["sum"] > 0)

    week_sums = [w["sum"] for w in weeks]
    max_week_sum = max(week_sums) or 1
    peak_week_idx = max(i for i, s in enumerate(week_sums) if s == max_week_sum)

    peak_date, peak_day_count, peak_day_wk, _ = max(
        all_days, key=lambda x: (x[1], x[0])
    )
    peak_day_short = f"{peak_date.day} {peak_date.strftime('%b').upper()}"

    max_day_count = max(c for _, c, _, _ in all_days) or 1

    # Language folding: keep top 5, fold remainder into "Other" directly from raw bytes
    raw_langs = sorted(
        data.get("languages") or [], key=lambda l: int(l.get("bytes") or 0), reverse=True
    )
    total_bytes = sum(int(l.get("bytes") or 0) for l in raw_langs)
    display_langs: list[dict] = []
    if total_bytes > 0:
        named = [l for l in raw_langs if l.get("name") != "Other"]
        top5 = named[:5]
        rest_bytes = total_bytes - sum(int(l.get("bytes") or 0) for l in top5)
        for item in top5:
            b = int(item.get("bytes") or 0)
            display_langs.append(
                {
                    "name": item["name"],
                    "bytes": b,
                    "pct": (b / total_bytes) * 100.0,
                }
            )
        if rest_bytes > 0:
            display_langs.append(
                {
                    "name": "Other",
                    "bytes": rest_bytes,
                    "pct": (rest_bytes / total_bytes) * 100.0,
                }
            )

    gen_raw = data.get("generatedAt") or ""
    if gen_raw:
        gen_dt = dt.datetime.fromisoformat(gen_raw.replace("Z", "+00:00"))
        updated_str = gen_dt.strftime("%d %b %Y").upper()
    else:
        updated_str = all_days[-1][0].strftime("%d %b %Y").upper()

    # Month axis ticks: skip leading partial month (< 10 total days in dataset)
    seen_ym: set[tuple[int, int]] = set()
    month_ticks: list[tuple[int, str]] = []
    for wi, w in enumerate(weeks):
        for date_obj, _, _ in w["days"]:
            ym = (date_obj.year, date_obj.month)
            if ym in seen_ym:
                continue
            if month_day_counts.get(ym, 0) < 10:
                seen_ym.add(ym)
                continue
            seen_ym.add(ym)
            month_ticks.append((wi, date_obj.strftime("%b").upper()))

    return {
        "total": total,
        "weeks": weeks,
        "n_weeks": len(weeks),
        "active_days": active_days,
        "active_weeks": active_weeks,
        "max_week_sum": max_week_sum,
        "peak_week_idx": peak_week_idx,
        "peak_day_date": peak_date,
        "peak_day_count": peak_day_count,
        "peak_day_short": peak_day_short,
        "peak_day_wk": peak_day_wk,
        "max_day_count": max_day_count,
        "public_repo_count": int(data.get("publicRepoCount") or 0),
        "total_bytes": total_bytes,
        "total_mb": total_bytes / 1_000_000.0,
        "display_langs": display_langs,
        "updated_str": updated_str,
        "month_ticks": month_ticks,
    }


def fritsch_carlson_spline(
    pts: list[tuple[float, float]], y_min: float, y_max: float
) -> tuple[str, float]:
    """Compute a clamped monotone cubic Hermite spline as an SVG path 'd' string.

    Guarantees zero overshoot on flat zero-segments (e.g., quiet exam weeks sit
    dead-flat on the zero-datum hairline) while keeping active ridges silky-smooth.
    Also returns an approximate Euclidean arc length for stroke-dashoffset draw.
    """
    n = len(pts)
    if n == 0:
        return "", 0.0
    if n == 1:
        return f"M {pts[0][0]:.2f} {pts[0][1]:.2f}", 0.0

    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]

    # Step 1: interval widths & secant slopes
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    delta = [(ys[i + 1] - ys[i]) / h[i] if h[i] != 0 else 0.0 for i in range(n - 1)]

    # Step 2: initial tangents (endpoint one-sided, interior weighted harmonic/avg)
    m = [0.0] * n
    m[0] = delta[0]
    m[-1] = delta[-1]
    for i in range(1, n - 1):
        if delta[i - 1] * delta[i] <= 0.0:
            m[i] = 0.0
        else:
            m[i] = 0.5 * (delta[i - 1] + delta[i])

    # Step 3: Fritsch-Carlson monotonicity clamp
    for i in range(n - 1):
        if delta[i] == 0.0:
            m[i] = 0.0
            m[i + 1] = 0.0
        else:
            alpha = m[i] / delta[i]
            beta = m[i + 1] / delta[i]
            norm_sq = alpha * alpha + beta * beta
            if norm_sq > 9.0:
                tau = 3.0 / math.sqrt(norm_sq)
                m[i] = tau * alpha * delta[i]
                m[i + 1] = tau * beta * delta[i]

    # Step 4: emit cubic Bezier segments with strict [y_min, y_max] clamping
    cmds = [f"M {xs[0]:.2f} {ys[0]:.2f}"]
    arc_len = 0.0
    for i in range(n - 1):
        dx = h[i]
        c1x = xs[i] + dx / 3.0
        c1y = max(y_min, min(y_max, ys[i] + m[i] * dx / 3.0))
        c2x = xs[i + 1] - dx / 3.0
        c2y = max(y_min, min(y_max, ys[i + 1] - m[i + 1] * dx / 3.0))
        # Exact flatness guard: if both endpoints sit on y_max, keep control pts exact
        if ys[i] == y_max and ys[i + 1] == y_max:
            c1y = y_max
            c2y = y_max
        cmds.append(
            f"C {c1x:.2f} {c1y:.2f} {c2x:.2f} {c2y:.2f} {xs[i + 1]:.2f} {ys[i + 1]:.2f}"
        )
        # Approximate cubic arc length with 8 subdivisions
        px_prev, py_prev = xs[i], ys[i]
        for k in range(1, 9):
            u = k / 8.0
            mu = 1.0 - u
            bx = (
                mu**3 * xs[i]
                + 3 * mu**2 * u * c1x
                + 3 * mu * u**2 * c2x
                + u**3 * xs[i + 1]
            )
            by = (
                mu**3 * ys[i]
                + 3 * mu**2 * u * c1y
                + 3 * mu * u**2 * c2y
                + u**3 * ys[i + 1]
            )
            arc_len += math.hypot(bx - px_prev, by - py_prev)
            px_prev, py_prev = bx, by

    return " ".join(cmds), arc_len


# --------------------------------------------------------------------------- #
# Plate 1: Masthead (880 x 310)
# --------------------------------------------------------------------------- #
def build_masthead(theme: str) -> str:
    label = (
        "Riokishan EA — Monograph Edition 04. "
        "I spend my time learning, building, and thinking through computers "
        "while shaping the life I want."
    )
    c = Plate(WIDTH, MASTHEAD_H, label, theme)
    t = c.t

    # Top running head + 1px hairline rule
    head_l = c.text(
        0, 19, "ED. 04  ·  KERALA, INDIA  ·  UTC+05:30",
        "monom", 12, t["faint"], spacing=1.2,
    )
    head_r = c.text(
        WIDTH, 19, "MONOGRAPH  —  @RIOKISHANEA",
        "monom", 12, t["faint"], anchor="end", spacing=1.2,
    )
    top_rule = f'<line x1="0" y1="28" x2="{WIDTH}" y2="28" stroke="{t["rule"]}" stroke-width="1"/>'
    c.add(c.anim("rule", 0.0, top_rule))
    c.add(c.anim("fade", 0.05, head_l + head_r))

    # Monumental Asymmetric Wordmark (optical edge hang + dynamic kerning)
    name_size = 108.0
    name_track = -4.2
    ea_size = 100.0
    ea_track = -1.2
    name_w = get_font("disp").width("Riokishan", name_size, name_track)
    ea_w = get_font("serifd").width("EA", ea_size, ea_track)
    gap = 13.0
    x_name = -4.0
    x_ea = x_name + name_w + gap
    if x_ea + ea_w > 792.0:
        scale = 792.0 / (x_ea + ea_w)
        name_size = round(name_size * scale, 1)
        ea_size = round(ea_size * scale, 1)
        name_track = round(name_track * scale, 2)
        ea_track = round(ea_track * scale, 2)
        name_w = get_font("disp").width("Riokishan", name_size, name_track)
        x_ea = x_name + name_w + gap * scale

    wordmark = (
        c.text(x_name, 148, "Riokishan", "disp", name_size, t["ink"], spacing=name_track)
        + c.text(x_ea, 148, "EA", "serifd", ea_size, t["cobalt"], spacing=ea_track)
    )
    c.add(c.anim("rise", 0.08, wordmark))

    # Printer's Registration Crosshair (optically centered on cap-height band)
    cx, cy = 852.0, 110.0
    reg_static = (
        f'<circle cx="{cx}" cy="{cy}" r="20" fill="none" stroke="{t["rule"]}" stroke-width="1"/>'
        f'<circle cx="{cx}" cy="{cy}" r="5.5" fill="none" stroke="{t["cobalt"]}" stroke-width="1.1"/>'
        f'<circle cx="{cx}" cy="{cy}" r="1.4" fill="{t["cobalt"]}"/>'
        f'<line x1="{cx}" y1="{cy - 27}" x2="{cx}" y2="{cy - 11}" stroke="{t["ruleStrong"]}" stroke-width="0.9"/>'
        f'<line x1="{cx}" y1="{cy + 11}" x2="{cx}" y2="{cy + 27}" stroke="{t["ruleStrong"]}" stroke-width="0.9"/>'
        f'<line x1="{cx - 27}" y1="{cy}" x2="{cx - 11}" y2="{cy}" stroke="{t["ruleStrong"]}" stroke-width="0.9"/>'
        f'<line x1="{cx + 11}" y1="{cy}" x2="{cx + 27}" y2="{cy}" stroke="{t["ruleStrong"]}" stroke-width="0.9"/>'
    )
    if STATIC:
        c.add(reg_static)
    else:
        reg_rot = (
            f'<g>{reg_static}'
            f'<animateTransform attributeName="transform" type="rotate" '
            f'from="0 {cx} {cy}" to="360 {cx} {cy}" dur="60s" repeatCount="indefinite"/>'
            f"</g>"
        )
        c.add(c.anim("fade", 0.14, c.live(reg_rot)))

    # Editorial Epigraph (optical hanging quote on Line 1)
    q_w = get_font("serift").width("“", 24.5)
    epigraph = (
        c.text(
            2.0 - q_w * 0.55, 214,
            "“I spend my time learning, building, and thinking through",
            "serift", 24.5, t["ink2"],
        )
        + c.text(
            2.0, 247,
            "computers while shaping the life I want.”",
            "serift", 24.5, t["ink2"],
        )
    )
    c.add(c.anim("rise", 0.20, epigraph))

    # Bottom baseline hairline + quiet 3-point folio row
    bot_rule = f'<line x1="0" y1="276" x2="{WIDTH}" y2="276" stroke="{t["rule"]}" stroke-width="1"/>'
    folio = (
        c.text(0, 297, "B.TECH CS  ·  SEM 4", "mono", 12, t["faint"], spacing=1.1)
        + c.text(WIDTH / 2, 297, "MESCE  /  KTU", "mono", 12, t["faint"], anchor="middle", spacing=1.1)
        + c.text(WIDTH, 297, "FULL-STACK  &  DESIGN ENG.", "mono", 12, t["faint"], anchor="end", spacing=1.1)
    )
    c.add(c.anim("rule", 0.12, bot_rule))
    c.add(c.anim("fade", 0.28, folio))

    return c.render()


# --------------------------------------------------------------------------- #
# Plates 2, 3, 5: Reusable Section Header Plates (880 x 56)
# --------------------------------------------------------------------------- #
def build_section_header(num: str, title: str, meta: str, theme: str) -> str:
    label = f"{num} — {title} ({meta})"
    c = Plate(WIDTH, SECTION_H, label, theme)
    t = c.t

    idx_el = c.text(0, 38, num, "monom", 13, t["cobalt"], spacing=0.8)
    title_el = c.text(34, 39, title, "disp700", 34, t["ink"], spacing=-1.1)
    meta_el = c.text(WIDTH, 37, meta, "mono", 12, t["faint"], anchor="end", spacing=1.2)
    rule_el = f'<line x1="0" y1="52" x2="{WIDTH}" y2="52" stroke="{t["rule"]}" stroke-width="1"/>'

    c.add(c.anim("rise", 0.04, idx_el + title_el))
    c.add(c.anim("fade", 0.12, meta_el))
    c.add(c.anim("rule", 0.08, rule_el))
    return c.render()


# --------------------------------------------------------------------------- #
# Plate 4: Seismograph & Language Corpus Plate (880 x 408)
# --------------------------------------------------------------------------- #
def build_seismograph(theme: str, stats: dict) -> str:
    label = (
        f"53-week GitHub contribution seismograph: {stats['total']} contributions across "
        f"{stats['active_days']} active days ({stats['active_weeks']} of {stats['n_weeks']} weeks). "
        f"Peak week {stats['max_week_sum']}, peak day {stats['peak_day_count']} on {stats['peak_day_short']}. "
        f"Public corpus {stats['total_mb']:.2f} MB across {stats['public_repo_count']} repositories."
    )
    c = Plate(WIDTH, SEISMO_H, label, theme)
    t = c.t

    # Defs: restrained vertical gradient fade under seismograph ridge
    c.add_def(
        f'<linearGradient id="ridgeFill" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{t["cobalt"]}" stop-opacity="{t["areaTop"]}"/>'
        f'<stop offset="100%" stop-color="{t["cobalt"]}" stop-opacity="0"/>'
        f"</linearGradient>"
    )

    # ---- Band A: Monumental Floating Specimen Metrics (y=0..82) ----
    mb_val = f"{stats['total_mb']:.2f}"
    mb_num_w = get_font("disp700").width(mb_val, 46, -1.8)

    col1 = (
        c.text(0, 48, f"{stats['total']:,}", "disp700", 46, t["ink"], spacing=-1.8)
        + c.text(0, 70, "CONTRIBUTIONS  ·  12M", "mono", 12, t["faint"], spacing=1.0)
    )
    col2 = (
        c.text(230, 48, str(stats["active_days"]), "disp700", 46, t["ink"], spacing=-1.8)
        + c.text(
            230, 70,
            f"ACTIVE DAYS  ·  {stats['active_weeks']}/{stats['n_weeks']} WKS",
            "mono", 12, t["faint"], spacing=1.0,
        )
    )
    col3 = (
        c.text(476, 48, mb_val, "disp700", 46, t["ink"], spacing=-1.8)
        + c.text(476 + mb_num_w + 7, 48, "MB", "serift", 21, t["cobalt"])
        + c.text(
            476, 70,
            f"PUBLIC CORPUS  ·  {stats['public_repo_count']} REPOS",
            "mono", 12, t["faint"], spacing=1.0,
        )
    )
    stamp_right = (
        c.text(
            WIDTH, 47,
            f"PEAK  ·  {stats['peak_day_short']}",
            "monom", 12, t["vermilion"], anchor="end", spacing=1.0,
        )
        + c.text(
            WIDTH, 70,
            f"{stats['peak_day_count']} commits in one day",
            "serift", 15.5, t["ink2"], anchor="end",
        )
    )
    c.add(c.anim("rise", 0.04, col1 + col2 + col3))
    c.add(c.anim("fade", 0.14, stamp_right))

    # ---- Band B: 53-Week Seismographic Score (y=102..252) ----
    baseline_y = 188.0
    ridge_top_y = 118.0
    max_ridge_h = baseline_y - ridge_top_y  # 70.0 px

    # Micro-legend flush-right (computed dynamically so zero overlap)
    daily_lbl = "DAILY"
    weekly_lbl = "WEEKLY"
    daily_w = get_font("mono").width(daily_lbl, 12, 1.0)
    weekly_w = get_font("mono").width(weekly_lbl, 12, 1.0)
    x_daily_txt = WIDTH
    x_daily_tick = x_daily_txt - daily_w - 8.0
    x_weekly_txt = x_daily_tick - 18.0
    x_weekly_line_r = x_weekly_txt - weekly_w - 7.0
    x_weekly_line_l = x_weekly_line_r - 12.0

    legend = (
        f'<line x1="{x_weekly_line_l:.1f}" y1="98" x2="{x_weekly_line_r:.1f}" y2="98" '
        f'stroke="{t["cobalt"]}" stroke-width="1.8"/>'
        + c.text(x_weekly_txt, 102, weekly_lbl, "mono", 12, t["faint"], anchor="end", spacing=1.0)
        + f'<line x1="{x_daily_tick:.1f}" y1="93" x2="{x_daily_tick:.1f}" y2="103" '
        f'stroke="{t["aqua"]}" stroke-width="1.8"/>'
        + c.text(x_daily_txt, 102, daily_lbl, "mono", 12, t["faint"], anchor="end", spacing=1.0)
    )
    c.add(c.anim("fade", 0.18, legend))

    # 53 week meridians + points
    weeks = stats["weeks"]
    n_weeks = stats["n_weeks"]
    dx = WIDTH / max(1, n_weeks - 1)
    max_wk = float(stats["max_week_sum"])

    meridians = []
    pts: list[tuple[float, float]] = []
    for i, w in enumerate(weeks):
        xi = i * dx
        is_active = w["sum"] > 0
        op = "0.82" if is_active else "0.35"
        sw = "0.7" if is_active else "0.5"
        meridians.append(
            f'<line x1="{xi:.2f}" y1="116" x2="{xi:.2f}" y2="222" '
            f'stroke="{t["rule"]}" stroke-width="{sw}" opacity="{op}"/>'
        )
        yi = baseline_y - (w["sum"] / max_wk) * max_ridge_h
        pts.append((xi, yi))

    c.add(c.anim("fade", 0.08, "".join(meridians)))

    # Clamped Fritsch-Carlson monotone spline (dead-flat on zero exam weeks!)
    ridge_d, arc_len = fritsch_carlson_spline(pts, ridge_top_y - 2.0, baseline_y)
    area_d = f"{ridge_d} L {WIDTH:.2f} {baseline_y:.2f} L 0.00 {baseline_y:.2f} Z"

    # Area fill + ridge stroke + zero-datum baseline hairline
    area_el = f'<path d="{area_d}" fill="url(#ridgeFill)"/>'
    c.add(c.anim("fade", 0.30, area_el, dur=0.75))

    base_line = (
        f'<line x1="0" y1="{baseline_y:.1f}" x2="{WIDTH}" y2="{baseline_y:.1f}" '
        f'stroke="{t["ruleStrong"]}" stroke-width="1"/>'
    )
    c.add(c.anim("rule", 0.06, base_line))

    if STATIC:
        ridge_el = (
            f'<path d="{ridge_d}" fill="none" stroke="{t["cobalt"]}" '
            f'stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round"/>'
        )
    else:
        dash = round(arc_len * 1.06, 1)
        ridge_el = (
            f'<path d="{ridge_d}" fill="none" stroke="{t["cobalt"]}" '
            f'stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round" '
            f'class="draw" stroke-dasharray="{dash}" stroke-dashoffset="{dash}" '
            f'style="animation-delay:0.12s"/>'
        )
    c.add(ridge_el)

    # Peak exhibition stamp (vermilion)
    pk_i = stats["peak_week_idx"]
    pk_x, pk_y = pts[pk_i]
    pk_label = f"{stats['max_week_sum']} WK  ·  {stats['peak_day_count']} ON {stats['peak_day_short']}"
    pk_lbl_w = get_font("monom").width(pk_label, 12, 0.9)
    # Place right of leader unless it would approach the micro-legend
    legend_left_x = x_weekly_line_l - 28.0
    if pk_x + 9.0 + pk_lbl_w < legend_left_x:
        pk_txt_x = pk_x + 9.0
        pk_anchor = None
    else:
        pk_txt_x = pk_x - 9.0
        pk_anchor = "end"

    leader_line = (
        f'<line x1="{pk_x:.2f}" y1="{pk_y - 5.5:.2f}" x2="{pk_x:.2f}" y2="93.0" '
        f'stroke="{t["vermilion"]}" stroke-width="1"/>'
    )
    pk_dot = (
        f'<circle cx="{pk_x:.2f}" cy="{pk_y:.2f}" r="4.0" '
        f'fill="{t["vermilion"]}" stroke="{t["canvas"]}" stroke-width="1.5"/>'
    )
    pk_breath = c.live(
        f'<circle cx="{pk_x:.2f}" cy="{pk_y:.2f}" r="4.0" fill="none" '
        f'stroke="{t["vermilion"]}" stroke-width="1.2" opacity="0.55">'
        f'<animate attributeName="r" values="4.0;10.5;4.0" dur="3.6s" repeatCount="indefinite"/>'
        f'<animate attributeName="opacity" values="0.55;0;0.55" dur="3.6s" repeatCount="indefinite"/>'
        f"</circle>"
    )
    pk_txt = c.text(
        pk_txt_x, 102, pk_label, "monom", 12, t["vermilion"],
        anchor=pk_anchor, spacing=0.9,
    )
    c.add(c.anim("fade", 0.42, leader_line + pk_txt + pk_breath + pk_dot))

    # Lower mirrored daily pulse stems (all active days)
    max_day = float(stats["max_day_count"])
    stem_groups: list[str] = []
    for wi, w in enumerate(weeks):
        xi = wi * dx
        wk_stems = []
        for _, cnt, di in w["days"]:
            if cnt <= 0:
                continue
            sx = max(1.0, min(WIDTH - 1.0, xi + (di - 3) * 1.9))
            sh = 4.0 + (cnt / max_day) * 28.0
            col = t["aqua"] if cnt >= 5 else t["ink2"]
            op = "0.95" if cnt >= 5 else "0.55"
            wk_stems.append(
                f'<line x1="{sx:.2f}" y1="191.5" x2="{sx:.2f}" y2="{191.5 + sh:.2f}" '
                f'stroke="{col}" stroke-width="1.55" opacity="{op}"/>'
            )
        if wk_stems:
            delay = 0.22 + (wi / max(1, n_weeks)) * 0.55
            stem_groups.append(c.anim("fade", delay, "".join(wk_stems), dur=0.45))
    c.add("".join(stem_groups))

    # Month axis (y=244) with collision guard
    month_parts: list[str] = []
    last_mx = -999.0
    for wi, m_lbl in stats["month_ticks"]:
        mx = wi * dx
        if mx - last_mx < 42.0:
            continue
        mw = get_font("mono").width(m_lbl, 12, 1.0)
        if mx + mw > WIDTH:
            mx = WIDTH - mw
        month_parts.append(
            c.text(mx, 244, m_lbl, "mono", 12, t["faint"], spacing=1.0)
        )
        last_mx = mx
    c.add(c.anim("fade", 0.22, "".join(month_parts)))

    # ---- Band C: Sharp Architectural Language Corpus Strip (y=268..400) ----
    c.add(c.anim("rule", 0.16, f'<line x1="0" y1="268" x2="{WIDTH}" y2="268" stroke="{t["rule"]}" stroke-width="1"/>'))

    corpus_hdr = (
        c.text(0, 292, "CORPUS BY LANGUAGE", "mono", 12, t["faint"], spacing=1.2)
        + c.text(WIDTH, 292, f"{stats['total_bytes']:,} B", "mono", 12, t["ink2"], anchor="end", spacing=0.6)
    )
    c.add(c.anim("fade", 0.24, corpus_hdr))

    langs = stats["display_langs"]

    def lang_color(name: str) -> str:
        tok = LANG_TOKEN_MAP.get(name, "otherBar")
        return t[tok]

    # Sharp rx="0" proportional bar
    seg_gap = 1.5
    bar_y = 306.0
    bar_h = 18.0
    if langs:
        usable_w = WIDTH - seg_gap * max(0, len(langs) - 1)
        segs = []
        cursor_x = 0.0
        for idx, item in enumerate(langs):
            if idx == len(langs) - 1:
                sw = max(2.0, WIDTH - cursor_x)
            else:
                sw = max(4.0, usable_w * (item["pct"] / 100.0))
            segs.append(
                f'<rect x="{cursor_x:.2f}" y="{bar_y:.1f}" width="{sw:.2f}" '
                f'height="{bar_h:.1f}" fill="{lang_color(item["name"])}"/>'
            )
            cursor_x += sw + seg_gap
        c.add(c.anim("wipe", 0.34, "".join(segs)))

        # Swiss caliper legend (dynamic single-row justified, wraps to 3x2 if tight)
        swatch_sz = 7.0
        item_widths: list[float] = []
        for item in langs:
            nw = get_font("sansm").width(item["name"], 13.5)
            pw = get_font("mono").width(f"{item['pct']:.1f}%", 12.5)
            item_widths.append(swatch_sz + 7.0 + nw + 6.0 + pw)

        total_items_w = sum(item_widths)
        min_gap = 26.0
        legend_items = []
        if total_items_w + min_gap * max(0, len(langs) - 1) <= WIDTH:
            # Flush-left to flush-right Swiss justified single line
            gap_w = (WIDTH - total_items_w) / max(1, len(langs) - 1)
            lx = 0.0
            ly = 351.0
            for item, iw in zip(langs, item_widths):
                pct_str = f"{item['pct']:.1f}%"
                nw = get_font("sansm").width(item["name"], 13.5)
                legend_items.append(
                    f'<rect x="{lx:.2f}" y="{ly - 8.5:.1f}" width="{swatch_sz}" height="{swatch_sz}" '
                    f'fill="{lang_color(item["name"])}"/>'
                    + c.text(lx + swatch_sz + 7.0, ly, item["name"], "sansm", 13.5, t["ink"])
                    + c.text(lx + swatch_sz + 7.0 + nw + 6.0, ly, pct_str, "mono", 12.5, t["faint"])
                )
                lx += iw + gap_w
        else:
            # Fallback 2 rows of 3
            col_xs = [0.0, 300.0, 600.0]
            for idx, item in enumerate(langs[:6]):
                lx = col_xs[idx % 3]
                ly = 344.0 + (idx // 3) * 24.0
                nw = get_font("sansm").width(item["name"], 13.5)
                pct_str = f"{item['pct']:.1f}%"
                legend_items.append(
                    f'<rect x="{lx:.2f}" y="{ly - 8.5:.1f}" width="{swatch_sz}" height="{swatch_sz}" '
                    f'fill="{lang_color(item["name"])}"/>'
                    + c.text(lx + swatch_sz + 7.0, ly, item["name"], "sansm", 13.5, t["ink"])
                    + c.text(lx + swatch_sz + 7.0 + nw + 6.0, ly, pct_str, "mono", 12.5, t["faint"])
                )
        c.add(c.anim("rise", 0.38, "".join(legend_items)))

    # Bottom closing hairline + colophon timestamp
    c.add(c.anim("rule", 0.24, f'<line x1="0" y1="382" x2="{WIDTH}" y2="382" stroke="{t["rule"]}" stroke-width="1"/>'))
    ts_el = c.text(
        WIDTH, 400,
        f"SYNCED {stats['updated_str']}  ·  DAILY ACTIONS",
        "mono", 12, t["faint"], anchor="end", spacing=0.8,
    )
    c.add(c.anim("fade", 0.42, ts_el))

    return c.render()


def main() -> None:
    if not DATA_FILE.exists():
        sys.exit(f"Missing {DATA_FILE}. Run scripts/fetch_data.py first.")
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    stats = compute_stats(data)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    rhythm_meta = f"LIVE  ·  {stats['n_weeks']} WEEKS  ·  {stats['public_repo_count']} REPOS"
    outputs: dict[str, str] = {}
    for theme in ("dark", "light"):
        outputs[f"masthead-{theme}.svg"] = build_masthead(theme)
        outputs[f"section-work-{theme}.svg"] = build_section_header(
            "01", "Selected work", "04 FEATURED  ·  2025–2026", theme
        )
        outputs[f"section-rhythm-{theme}.svg"] = build_section_header(
            "02", "Rhythm & corpus", rhythm_meta, theme
        )
        outputs[f"seismograph-{theme}.svg"] = build_seismograph(theme, stats)
        outputs[f"section-field-{theme}.svg"] = build_section_header(
            "03", "Field notes", "STACK  ·  NOW  ·  CONTACT", theme
        )

    for fname, content in outputs.items():
        path = OUT_DIR / fname
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path.name} ({len(content.encode('utf-8')) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
