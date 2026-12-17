#!/usr/bin/env python3
"""Render the 2400x1200 (<1 MiB) openllms-card/v2 Retina Card for RTX 5090 Laptop 24 GB.

Generates self-contained HTML from assets/rtx5090_wave2_card.json (via openllms-bench
cards/render_retina_card.py when OPENLLMS_CARDS_DIR is provided, or directly from the
checked-in HTML snapshot) and screenshots at 2x Retina (2400x1200, <1 MiB PNG).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
CARD_JSON = ASSETS / "rtx5090_wave2_card.json"
HTML_PATH = ASSETS / "rtx5090-overlord-wave2-card.html"
OUT_PNG = ASSETS / "rtx5090-overlord-wave2-card.png"


def optimize_png_under_1mb(png_path: Path, max_bytes: int = 980_000) -> int:
    sz = png_path.stat().st_size
    if sz <= max_bytes:
        return sz
    try:
        from PIL import Image
        im = Image.open(png_path).convert("RGBA")
        q = im.convert("RGB").quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        q.save(png_path, format="PNG", optimize=True)
        return png_path.stat().st_size
    except Exception:
        return sz


def maybe_rebuild_html() -> None:
    cards_dir_env = os.environ.get("OPENLLMS_CARDS_DIR", "").strip()
    if not cards_dir_env:
        return
    cards_dir = Path(cards_dir_env)
    if not (cards_dir / "render_retina_card.py").is_file():
        return
    sys.path.insert(0, str(cards_dir))
    import render_retina_card as rrc  # noqa: E402

    data = json.loads(CARD_JSON.read_text(encoding="utf-8"))
    gradients = [
        "linear-gradient(90deg,#10b981,#34d399,#22d3ee)",
        "linear-gradient(90deg,#06b6d4,#22d3ee,#34d399)",
        "linear-gradient(90deg,#f59e0b,#fbbf24,#fde047)",
        "linear-gradient(90deg,#14b8a6,#2dd4bf,#38bdf8)",
        "linear-gradient(90deg,#06b6d4,#38bdf8,#818cf8)",
        "linear-gradient(90deg,#8b5cf6,#a78bfa,#c084fc)",
        "linear-gradient(90deg,#6366f1,#818cf8,#38bdf8)",
        "linear-gradient(90deg,#ec4899,#f472b6,#c084fc)",
        "linear-gradient(90deg,#f59e0b,#fb923c,#fbbf24)",
    ]
    names = tuple(p["name"] for p in data["intelligence_column"]["pillars"])
    rrc.CANONICAL_INTELLIGENCE_PILLARS = names
    rrc.PILLAR_GRADIENTS = {n: gradients[i % len(gradients)] for i, n in enumerate(names)}
    HTML_PATH.write_text(rrc.render_html(data), encoding="utf-8")


def main() -> int:
    maybe_rebuild_html()
    if not HTML_PATH.is_file():
        raise FileNotFoundError(f"Missing {HTML_PATH}; set OPENLLMS_CARDS_DIR to regenerate from JSON.")
    with sync_playwright() as p:
        browser = None
        for ch in ("chrome", "msedge", None):
            try:
                kw = {"headless": True, "args": ["--no-sandbox", "--disable-gpu"]}
                browser = p.chromium.launch(channel=ch, **kw) if ch else p.chromium.launch(**kw)
                break
            except Exception:
                continue
        if browser is None:
            raise RuntimeError("No Chromium/Chrome/Edge browser available for Playwright.")
        ctx = browser.new_context(viewport={"width": 1200, "height": 600}, device_scale_factor=2)
        page = ctx.new_page()
        page.goto(HTML_PATH.as_uri(), wait_until="load")
        page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
        page.screenshot(path=str(OUT_PNG), type="png")
        ctx.close()
        browser.close()
    sz = optimize_png_under_1mb(OUT_PNG)
    print(f"Rendered 2400x1200 Retina card: {OUT_PNG} ({sz / 1024:.1f} KiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
