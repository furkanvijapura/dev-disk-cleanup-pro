"""Builds the launch graphics (light design): Gemini artwork on the right, exact text on the left.

Text is set as SVG text, never by the image model, so names and keywords are always spelled right.
Usage: /usr/bin/python3 make_graphics.py <output-folder>   (needs Google Chrome for rendering)
The earlier dark design is in make_graphics_dark.py.
"""
import base64
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
OUT = Path(sys.argv[1])
ART = base64.b64encode((HERE / "gemini-art.jpg").read_bytes()).decode()
ART_W, ART_H = 2880, 1440

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

INK, BODY, MUTED = "#0f172a", "#334155", "#64748b"
INDIGO, GREEN, GREEN_DARK = "#4338ca", "#10b981", "#047857"

KEYWORDS = ["DerivedData", "node_modules", ".gradle", "Pods", ".venv", "Docker"]
AGENTS = "Claude Code · Codex · Cursor · Gemini CLI · Copilot"
WATERMARK = "github.com/furkanvijapura/dev-disk-cleanup-pro"


def esc(body):
    return body.replace("&", "&amp;").replace("<", "&lt;")


def text(x, y, body, size, fill, weight=400, family=SANS, anchor="start", extra=""):
    return (f'<text x="{x}" y="{y}" fill="{fill}" font-family="{family}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}" {extra}>{esc(body)}</text>')


def chips(x, y, size, max_w, gap=8, pad=11):
    """Keyword chips in rows that fit max_w. Monospace width is about 0.6em per character."""
    h = round(size * 2.0)
    out, cx, cy = [], x, y
    for word in KEYWORDS:
        w = round(len(word) * size * 0.602 + pad * 2)
        if cx + w > x + max_w:
            cx, cy = x, cy + h + gap
        out.append(f'<rect x="{cx}" y="{cy}" width="{w}" height="{h}" rx="{round(h * 0.3)}" fill="#ffffff" '
                   f'stroke="#c7d2fe" stroke-width="1.2"/>')
        out.append(text(cx + w / 2, cy + h / 2 + size * 0.36, word, size, INDIGO, 500, MONO, "middle"))
        cx += w + gap
    return "".join(out), cy + h


def logo(x, y, s):
    """Small drive-with-sparkle mark, drawn as shapes."""
    return (f'<g transform="translate({x} {y}) scale({s})">'
            f'<rect width="40" height="40" rx="11" fill="{GREEN}"/>'
            f'<rect x="9" y="12" width="22" height="17" rx="3.5" fill="none" stroke="#ffffff" stroke-width="2.4"/>'
            f'<path d="M9 23.5h22" stroke="#ffffff" stroke-width="2.4"/>'
            f'<circle cx="26" cy="26.2" r="1.6" fill="#ffffff"/>'
            f'<path d="M30 5l1.8 3.6 3.6 1.8-3.6 1.8-1.8 3.6-1.8-3.6-3.6-1.8 3.6-1.8z" fill="#fde68a"/></g>')


def stat_card(x, y, s):
    """Numbers from one real read-only audit of a developer's Mac, labelled as such."""
    w, h = round(430 * s), round(64 * s)
    return "".join([
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{round(14 * s)}" fill="#ffffff" stroke="#e2e8f0"/>',
        text(x + round(18 * s), y + round(25 * s), "One real audit found", round(13 * s), MUTED),
        text(x + round(18 * s), y + round(50 * s), "38.3 GiB", round(20 * s), GREEN_DARK, 700),
        text(x + round(112 * s), y + round(50 * s), "safe to rebuild", round(15 * s), BODY),
        text(x + round(236 * s), y + round(50 * s), "24.6 GiB", round(20 * s), "#b45309", 700),
        text(x + round(330 * s), y + round(50 * s), "to review", round(15 * s), BODY),
    ])


def card(width, height, s, kind, head=50):
    # Zoom the art and let its bottom-right corner hang off the frame, so the corner mark is cropped out.
    art_h = height * (1.12 if kind != "header" else 1.15)
    art_w = art_h * ART_W / ART_H
    art_x = width - art_w + art_w * 0.03   # keep the trash bin in frame
    art_y = height - art_h + art_h * 0.10   # the mark sits below the bin, so crop it off the bottom
    x = round(64 * s)
    p = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<defs><linearGradient id="fade" x1="0" x2="1"><stop offset="0" stop-color="#f7f8fe" stop-opacity="1"/>'
        '<stop offset="0.42" stop-color="#f7f8fe" stop-opacity="0.85"/><stop offset="0.56" stop-color="#f7f8fe" stop-opacity="0"/>'
        '</linearGradient></defs>',
        f'<rect width="{width}" height="{height}" fill="#f6f7fe"/>',
        f'<image href="data:image/jpeg;base64,{ART}" x="{art_x:.0f}" y="{art_y:.0f}" width="{art_w:.0f}" height="{art_h:.0f}"/>',
        f'<rect width="{width}" height="{height}" fill="url(#fade)"/>',
    ]
    if kind == "header":
        y = round(height * 0.24)
        p.append(logo(x, y - round(30 * s), 0.85 * s))
        p.append(text(x + round(44 * s), y - round(7 * s), "dev-disk-cleanup-pro", round(19 * s), INDIGO, 700))
        p.append(text(x, y + round(50 * s), "Find the gigabytes your dev tools left behind.", round(head * s), INK, 800, extra='letter-spacing="-0.8"'))
        p.append(text(x, y + round(88 * s), "Audit first. Nothing moves until you approve it. Free and open source (MIT).", round(19 * s), BODY))
        chip_svg, end = chips(x, y + round(112 * s), round(15 * s), round(720 * s))
        p.append(chip_svg)
        p.append(text(x, height - round(26 * s), WATERMARK, round(13 * s), MUTED, 400, MONO))
    else:
        y = round((height - 470 * s) / 2)
        p.append(logo(x, y, s))
        p.append(text(x + round(52 * s), y + round(27 * s), "dev-disk-cleanup-pro", round(21 * s), INDIGO, 700))
        p.append(text(x, y + round(96 * s), "Find the gigabytes", round(head * s), INK, 800, extra='letter-spacing="-1.2"'))
        p.append(text(x, y + round(96 * s) + round(head * 1.12 * s), "your dev tools left behind.", round(head * s), INK, 800, extra='letter-spacing="-1.2"'))
        p.append(text(x, y + round(194 * s), "Audit first. Nothing moves until you approve it.", round(20 * s), BODY))
        chip_svg, end = chips(x, y + round(216 * s), round(15 * s), round(440 * s))
        p.append(chip_svg)
        p.append(stat_card(x, end + round(16 * s), s))
        line_y = end + round(16 * s) + round(64 * s) + round(30 * s)
        p.append(text(x, line_y, "Works with " + AGENTS, round(14 * s), MUTED))
        pill_y, pill_w, pill_h = line_y + round(16 * s), round(232 * s), round(34 * s)
        p.append(f'<rect x="{x}" y="{pill_y}" width="{pill_w}" height="{pill_h}" rx="{pill_h // 2}" fill="{GREEN}"/>')
        p.append(text(x + pill_w / 2, pill_y + pill_h * 0.66, "Free · MIT · Open source", round(15 * s), "#ffffff", 700, anchor="middle"))
        p.append(text(x, height - round(22 * s), WATERMARK, round(13 * s), MUTED, 400, MONO))
    p.append("</svg>")
    return "".join(p)


SPECS = {
    "social-preview": (1280, 640, 1.0, "card", 50),
    "x-card": (1200, 675, 1.0, "card", 44),
    "linkedin-card": (1200, 627, 0.97, "card", 44),
    "readme-header": (1280, 400, 1.0, "header", 34),
}

OUT.mkdir(parents=True, exist_ok=True)
chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
profile = OUT / ".chrome-profile"
for name, (w, h, s, kind, head) in SPECS.items():
    svg = OUT / f"{name}.svg"
    svg.write_text(card(w, h, s, kind, head))
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={profile}",
                    f"--window-size={w},{h}", f"--screenshot={OUT / (name + '.png')}", svg.as_uri()],
                   capture_output=True, check=True)
    svg.unlink()
    print(name, w, h)
subprocess.run(["rm", "-rf", str(profile)])
