"""Builds the launch graphics: Gemini artwork on the right, exact text on the left.

Text is set as SVG text (never by the image model), so names and keywords are always spelled right.
"""
import base64
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
OUT = Path(sys.argv[1])
ART = base64.b64encode((HERE / "gemini-art-dark.jpg").read_bytes()).decode()
ART_W, ART_H = 2560, 1280

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

# Folders and caches that fill a developer's disk: the words people search for.
KEYWORDS = [
    "DerivedData", "node_modules", ".gradle", "Pods",
    ".venv", "target/", "Docker", ".next",
    "pub-cache", "conda pkgs", "simulators", "~/.npm",
]
AGENTS = "Works with Claude Code · Codex · Cursor · Gemini CLI · Copilot"
WATERMARK = "github.com/furkanvijapura/dev-disk-cleanup-pro"


def chips(x, y, size, max_w, gap=10, pad=12, h=None):
    """Keyword chips laid out in rows that fit max_w. Monospace width is about 0.6em per character."""
    h = h or round(size * 2.0)
    out, cx, cy = [], x, y
    for word in KEYWORDS:
        w = round(len(word) * size * 0.602 + pad * 2)
        if cx + w > x + max_w:
            cx, cy = x, cy + h + gap
        out.append(
            f'<rect x="{cx}" y="{cy}" width="{w}" height="{h}" rx="{h // 2}" fill="#10b981" fill-opacity="0.12" '
            f'stroke="#34d399" stroke-opacity="0.45"/>'
            f'<text x="{cx + w / 2}" y="{cy + h / 2 + size * 0.36}" fill="#a7f3d0" font-family="{MONO}" '
            f'font-size="{size}" text-anchor="middle">{word.replace("&", "&amp;")}</text>'
        )
        cx += w + gap
    return "".join(out), cy + h


def card(width, height, s, header=False, col_px=None):
    """s = scale factor for type; layout is a left text column over a dark fade, art anchored right."""
    # Zoom the art 15% and let its bottom-right corner hang off the frame, so the
    # corner mark is cropped out; the empty top of the art absorbs the rest.
    art_h = height * 1.15
    art_w = art_h * ART_W / ART_H
    art_x = width - art_w + art_w * 0.08
    art_y = height - art_h + art_h * 0.06
    x = round(64 * s)
    col = col_px or (round(560 * s) if not header else round(600 * s))
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<defs><linearGradient id="fade" x1="0" x2="1">'
        '<stop offset="0" stop-color="#0b1020" stop-opacity="0.95"/>'
        '<stop offset="0.38" stop-color="#0b1020" stop-opacity="0.75"/>'
        '<stop offset="0.6" stop-color="#0b1020" stop-opacity="0"/></linearGradient></defs>',
        f'<rect width="{width}" height="{height}" fill="#121735"/>',
        f'<image href="data:image/jpeg;base64,{ART}" x="{art_x:.0f}" y="{art_y:.0f}" width="{art_w:.0f}" height="{art_h:.0f}" preserveAspectRatio="xMidYMid slice"/>',
        f'<rect width="{width}" height="{height}" fill="url(#fade)"/>',
    ]
    if header:
        y = round(height * 0.30)
        parts.append(f'<text x="{x}" y="{y}" fill="#f8fafc" font-family="{SANS}" font-size="{round(52 * s)}" font-weight="700" letter-spacing="-1">dev-disk-cleanup-pro</text>')
        parts.append(f'<text x="{x}" y="{y + round(44 * s)}" fill="#e2e8f0" font-family="{SANS}" font-size="{round(23 * s)}">Audit-first disk cleanup for developer Macs. Nothing moves until you approve it.</text>')
        chip_svg, end = chips(x, y + round(72 * s), round(15 * s), col)
        parts.append(chip_svg)
        parts.append(f'<text x="{x}" y="{end + round(34 * s)}" fill="#94a3b8" font-family="{SANS}" font-size="{round(16 * s)}">{AGENTS}  ·  Free, MIT</text>')
    else:
        y = round((height - 430 * s) / 2 + 40 * s)  # centre the text block vertically
        parts.append(f'<text x="{x}" y="{y}" fill="#f8fafc" font-family="{SANS}" font-size="{round(50 * s)}" font-weight="700" letter-spacing="-1.2">dev-disk-cleanup-pro</text>')
        parts.append(f'<text x="{x}" y="{y + round(50 * s)}" fill="#e2e8f0" font-family="{SANS}" font-size="{round(25 * s)}">Audit-first disk cleanup for developer Macs.</text>')
        parts.append(f'<text x="{x}" y="{y + round(84 * s)}" fill="#e2e8f0" font-family="{SANS}" font-size="{round(25 * s)}">Nothing moves until you approve it.</text>')
        parts.append(f'<text x="{x}" y="{y + round(136 * s)}" fill="#94a3b8" font-family="{SANS}" font-size="{round(15 * s)}" letter-spacing="1.5">FINDS AND SIZES</text>')
        chip_svg, end = chips(x, y + round(152 * s), round(16 * s), col)
        parts.append(chip_svg)
        parts.append(f'<text x="{x}" y="{end + round(40 * s)}" fill="#cbd5e1" font-family="{SANS}" font-size="{round(16 * s)}">{AGENTS}</text>')
        pill_y = end + round(64 * s)
        pill_w, pill_h = round(250 * s), round(40 * s)
        parts.append(f'<rect x="{x}" y="{pill_y}" width="{pill_w}" height="{pill_h}" rx="{pill_h // 2}" fill="#10b981"/>')
        parts.append(f'<text x="{x + pill_w / 2}" y="{pill_y + pill_h * 0.66}" fill="#052e1f" font-family="{SANS}" font-size="{round(17 * s)}" font-weight="700" text-anchor="middle">Free · MIT · Open source</text>')
    # Watermark: the repo address, so any copy points back to GitHub.
    parts.append(f'<text x="{x}" y="{height - round(24 * s)}" fill="#ffffff" fill-opacity="0.55" font-family="{MONO}" font-size="{round(14 * s)}">{WATERMARK}</text>')
    parts.append("</svg>")
    return "".join(parts)


SPECS = {
    "social-preview": (1280, 640, 1.0, False, None),
    "x-card": (1200, 675, 1.0, False, 420),
    "linkedin-card": (1200, 627, 0.98, False, 420),
    "readme-header": (1280, 400, 0.9, True, None),
}

OUT.mkdir(parents=True, exist_ok=True)
chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
profile = HERE / "chrome-profile"
for name, (w, h, s, header, col_px) in SPECS.items():
    svg = OUT / f"{name}.svg"
    svg.write_text(card(w, h, s, header, col_px))
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={profile}",
                    f"--window-size={w},{h}", f"--screenshot={OUT / (name + '.png')}", svg.as_uri()],
                   capture_output=True, check=True)
    print(name, w, h)
subprocess.run(["rm", "-rf", str(profile)])
