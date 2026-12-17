#!/usr/bin/env python3
"""Render the Bonelli Systems 4K Retina Card (3840x2160) for Qwen4-35B-A3B Wave 3 on RTX 5090 Laptop 24 GB.

Authors HTML at 1280x720 logical pixels and renders via Playwright Chromium at
device_scale_factor=3 -> true native 3840x2160 4K PNG for zero-zoom legibility.
"""
from __future__ import annotations

from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
HTML_PATH = ASSETS / "rtx5090-overlord-wave3-4k.html"
OUT_PNG = ASSETS / "rtx5090-overlord-wave3-4k.png"


def main() -> int:
    if not HTML_PATH.is_file():
        raise FileNotFoundError(f"Missing {HTML_PATH}")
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
        ctx = browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=3)
        page = ctx.new_page()
        page.goto(HTML_PATH.as_uri(), wait_until="networkidle")
        page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
        page.wait_for_timeout(500)
        page.screenshot(path=str(OUT_PNG), type="png")
        ctx.close()
        browser.close()
    with Image.open(OUT_PNG) as im:
        w, h = im.size
    sz = OUT_PNG.stat().st_size
    print(f"Rendered 4K Retina card: {OUT_PNG} ({w}x{h}, {sz / 1024:.1f} KiB)")
    if (w, h) != (3840, 2160):
        raise RuntimeError(f"Expected 3840x2160, got {w}x{h}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
