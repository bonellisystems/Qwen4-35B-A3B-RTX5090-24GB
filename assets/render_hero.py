#!/usr/bin/env python3
"""Render assets/rtx5090-basalt-hero.html to a crisp 2400x1350 (2x retina) PNG."""
from __future__ import annotations

from pathlib import Path
from playwright.sync_api import sync_playwright

ASSETS = Path(__file__).resolve().parent
HTML_PATH = ASSETS / "rtx5090-basalt-hero.html"
OUT_PATH = ASSETS / "rtx5090-basalt-hero.png"


def main() -> int:
    with sync_playwright() as p:
        browser = None
        for ch in ("chrome", "msedge", None):
            try:
                browser = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
                break
            except Exception:
                continue
        if browser is None:
            raise RuntimeError("No Chromium/Chrome/Edge browser available for Playwright.")
        page = browser.new_page(viewport={"width": 1200, "height": 675}, device_scale_factor=2)
        page.goto(HTML_PATH.as_uri(), wait_until="networkidle")
        page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
        page.screenshot(path=str(OUT_PATH), full_page=False)
        browser.close()
    print(f"Rendered {OUT_PATH} ({OUT_PATH.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
