#!/usr/bin/env python3
"""Bonelli Systems Voxel Race Showcase Studio (8W & MAX SLO 16W).

Runs ciru-ai/voxel-race live against a local OpenAI-compatible server, captures
hardware-accelerated 1920x1080 WebGL video for:
  - Act I: Parallel live matrix build (?rec&boardDelay=manual)
  - Act II: Full-screen 1920x1080 interactive world-by-world tour (mouse-drag
    orbital camera sweeps, wheel zoom in/out, WASD/arrow flythrough, UI toggles,
    lower-third telemetry badge)
  - Act III: Final verified calibrated leaderboard hold (10s @ 1x)

Outputs per run:
  - Master 1x Real-Time Archive MP4 (1920x1080 60fps H.264 yuv420p +faststart)
  - X-Ready Condensed Social Cut MP4 (2:00-3:00, <512 MB; Act I condensed to ~50s)
  - 5120x2880 (5K) & 2560x1440 (2K) Bonelli Monograph contact sheets
  - Calibrated JSON receipt (exact usage.completion_tokens, wall_s, WebGL quality)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
VOXEL_DIR = ROOT / "repos" / "voxel-race"
FFMPEG_CANDIDATES = [
    shutil.which("ffmpeg"),
    r"C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe",
    r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
]
FFPROBE_CANDIDATES = [
    shutil.which("ffprobe"),
    r"C:\Program Files (x86)\ffmpeg\bin\ffprobe.exe",
    r"C:\Program Files\ffmpeg\bin\ffprobe.exe",
]


def find_bin(cands: list[str | None], name: str) -> str:
    for c in cands:
        if c and Path(c).exists():
            return str(c)
    raise RuntimeError(f"Could not locate {name}")


def http_json(url: str, method: str = "GET", timeout: float = 5.0) -> dict[str, Any]:
    req = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def media_duration(ffprobe: str, path: Path) -> float:
    out = subprocess.check_output(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def image_entropy_and_coverage(img_path: Path) -> tuple[float, float]:
    im = Image.open(img_path).convert("RGB").resize((320, 180))
    px = list(im.getdata())
    n = len(px)
    non_dark = sum(1 for (r, g, b) in px if (r + g + b) > 36) / max(n, 1)
    # Quantized RGB histogram entropy (bits)
    bins: dict[tuple[int, int, int], int] = {}
    for r, g, b in px:
        k = (r >> 4, g >> 4, b >> 4)
        bins[k] = bins.get(k, 0) + 1
    ent = 0.0
    for c in bins.values():
        p = c / n
        if p > 0:
            ent -= p * math.log2(p)
    return round(ent, 3), round(non_dark, 4)


def load_font(size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    candidates = []
    if mono:
        candidates += [
            win_fonts / ("consolab.ttf" if bold else "consola.ttf"),
            win_fonts / ("CascadiaMono.ttf"),
        ]
    else:
        candidates += [
            win_fonts / ("segoeuib.ttf" if bold else "segoeui.ttf"),
            win_fonts / ("arialbd.ttf" if bold else "arial.ttf"),
        ]
    for c in candidates:
        if c.exists():
            try:
                return ImageFont.truetype(str(c), size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def build_contact_sheet(
    worlds: list[dict[str, Any]],
    out_path: Path,
    width: int,
    height: int,
    title: str,
    subtitle: str,
) -> None:
    scale = width / 2560.0
    n = len(worlds)
    cols = 4
    rows = 2 if n <= 8 else 4
    bg = (2, 8, 18)
    card_bg = (7, 16, 30)
    gold = (231, 202, 112)
    ice = (110, 193, 226)
    ink = (244, 246, 249)
    ink2 = (194, 206, 222)
    border = (38, 54, 78)

    canvas = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(canvas)

    pad = int(28 * scale)
    hdr_h = int(116 * scale)
    ftr_h = int(42 * scale)
    gap = int(16 * scale)

    # Top accent hairline
    draw.rectangle([0, 0, width, int(4 * scale)], fill=gold)
    f_title = load_font(int(36 * scale), bold=True)
    f_sub = load_font(int(19 * scale), mono=True)
    f_tile = load_font(int((20 if rows == 2 else 16) * scale), bold=True)
    f_meta = load_font(int((15 if rows == 2 else 12) * scale), mono=True)
    f_ftr = load_font(int(16 * scale), mono=True)

    draw.text((pad, int(22 * scale)), "BONELLI SYSTEMS", fill=gold, font=f_meta)
    draw.text((pad, int(44 * scale)), title, fill=ink, font=f_title)
    draw.text((pad, int(88 * scale)), subtitle, fill=ice, font=f_sub)

    grid_top = hdr_h + int(8 * scale)
    grid_h = height - grid_top - ftr_h - pad
    grid_w = width - 2 * pad
    cell_w = (grid_w - (cols - 1) * gap) // cols
    cell_h = (grid_h - (rows - 1) * gap) // rows
    label_h = int((56 if rows == 2 else 42) * scale)
    img_h = cell_h - label_h

    for idx, w in enumerate(worlds[: cols * rows]):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (cell_w + gap)
        y0 = grid_top + r * (cell_h + gap)
        draw.rectangle([x0, y0, x0 + cell_w, y0 + cell_h], fill=card_bg, outline=border, width=max(1, int(2 * scale)))

        snap = Path(w["snapshot_path"]) if w.get("snapshot_path") else None
        if snap and snap.exists():
            im = Image.open(snap).convert("RGB")
            # Cover-crop into (cell_w - 4, img_h - 4)
            tw, th = cell_w - int(4 * scale), img_h - int(4 * scale)
            src_ratio = im.width / max(im.height, 1)
            dst_ratio = tw / max(th, 1)
            if src_ratio > dst_ratio:
                nw = int(im.height * dst_ratio)
                left = (im.width - nw) // 2
                im = im.crop((left, 0, left + nw, im.height))
            else:
                nh = int(im.width / dst_ratio)
                top = (im.height - nh) // 2
                im = im.crop((0, top, im.width, top + nh))
            im = im.resize((tw, th), Image.Resampling.LANCZOS)
            canvas.paste(im, (x0 + int(2 * scale), y0 + int(2 * scale)))

        ly = y0 + img_h + int(6 * scale)
        badge_txt = f"#{w['lane']:02d} {w['name']}"
        draw.text((x0 + int(10 * scale), ly), badge_txt, fill=ink, font=f_tile)
        sec_str = f"{w['seconds']:.1f}s" if w.get("seconds") is not None else "—"
        tok_str = f"{w.get('outputTokens', 0):,} tok"
        pk_str = f"{w.get('peakTokPerSec', 0):.0f} pk t/s"
        meta_txt = f"{tok_str} · {sec_str} · {pk_str}"
        draw.text((x0 + int(10 * scale), ly + int((25 if rows == 2 else 19) * scale)), meta_txt, fill=ink2, font=f_meta)

    draw.text(
        (pad, height - ftr_h + int(8 * scale)),
        f"Bonelli Systems · Applied AI Engineering · Qwen4-35B-A3B NVFP4 + DFlash2 · RTX 5090 Laptop 24GB · {width}×{height}",
        fill=ink2,
        font=f_ftr,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", optimize=True)


def run_interactive_world_visit(
    page: Any,
    url: str,
    world_info: dict[str, Any],
    duration_s: float,
) -> None:
    page.goto(url, wait_until="domcontentloaded", timeout=25000)
    page.wait_for_timeout(1200)

    # Inject Bonelli Monograph lower-third telemetry badge
    badge_title = f"WORLD #{world_info['lane']:02d} · {world_info['name'].upper()}"
    sec_s = f"{world_info['seconds']:.1f}s" if world_info.get("seconds") is not None else "—"
    badge_sub = (
        f"{world_info.get('outputTokens', 0):,} output tokens · "
        f"{world_info.get('avgDecodeTokPerSec') or 0:.1f} avg / {world_info.get('peakTokPerSec') or 0:.0f} pk tok/s · "
        f"built in {sec_s}"
    )
    page.evaluate(
        """([title, sub]) => {
          const old = document.getElementById('bonelli-tour-badge');
          if (old) old.remove();
          const el = document.createElement('div');
          el.id = 'bonelli-tour-badge';
          el.style.cssText = [
            'position:fixed', 'left:28px', 'bottom:26px', 'z-index:2147483647',
            'background:rgba(2,8,18,0.84)', 'backdrop-filter:blur(10px)',
            'border:1px solid rgba(231,202,112,0.55)', 'border-left:4px solid #E7CA70',
            'border-radius:10px', 'padding:12px 18px', 'pointer-events:none',
            'font-family:"JetBrains Mono",ui-monospace,Consolas,monospace',
            'box-shadow:0 12px 36px rgba(0,0,0,0.55)'
          ].join(';');
          el.innerHTML =
            '<div style="font-size:11px;letter-spacing:0.18em;color:#E7CA70;font-weight:700;margin-bottom:3px">BONELLI SYSTEMS · RTX 5090 24GB · FULL-SCREEN TOUR</div>' +
            '<div style="font-size:20px;font-weight:800;color:#F4F6F9;letter-spacing:-0.01em">' + title + '</div>' +
            '<div style="font-size:13px;color:#6EC1E2;margin-top:3px;font-weight:600">' + sub + '</div>';
          document.body.appendChild(el);
        }""",
        [badge_title, badge_sub],
    )

    t0 = time.monotonic()
    cx, cy = 960.0, 540.0

    # 1. Smooth 360-degree orbital mouse-drag sweep (azimuth + gentle elevation arc)
    page.mouse.move(cx - 260, cy + 20)
    page.mouse.down(button="left")
    steps_orbit = 34
    for k in range(1, steps_orbit + 1):
        frac = k / steps_orbit
        nx = (cx - 260) + 560.0 * frac
        ny = (cy + 20) - 90.0 * math.sin(frac * math.pi)
        page.mouse.move(nx, ny)
        page.wait_for_timeout(45)
    page.mouse.up(button="left")

    # 2. Zoom-in via wheel to inspect voxel architecture/lighting/water
    page.mouse.move(cx, cy)
    for _ in range(5):
        page.mouse.wheel(0, -140)
        page.wait_for_timeout(70)

    # 3. Click first interactive in-world UI button (day/night, lighting, camera preset) if present
    try:
        clicked = page.evaluate(
            """() => {
              const btns = [...document.querySelectorAll('button, input[type="button"], [role="button"]')]
                .filter(b => b.id !== 'bonelli-tour-badge' && b.offsetParent !== null && b.getBoundingClientRect().width > 12);
              const preferred = btns.find(b => /day|night|sunset|dusk|dawn|mode|cam|rain|light|aurora|neon|toggle/i.test(b.textContent || b.title || ''));
              const pick = preferred || btns[0];
              if (pick) { pick.click(); return (pick.textContent || 'btn').trim().slice(0, 40); }
              return null;
            }"""
        )
        if clicked:
            page.wait_for_timeout(500)
    except Exception:
        pass

    # 4. Short reverse orbital pan + WASD/arrow flythrough pulse + zoom-out for skyline silhouette
    page.mouse.move(cx + 220, cy - 30)
    page.mouse.down(button="left")
    for k in range(1, 20):
        frac = k / 19.0
        page.mouse.move((cx + 220) - 360.0 * frac, (cy - 30) + 55.0 * math.sin(frac * math.pi))
        page.wait_for_timeout(45)
    page.mouse.up(button="left")

    for key in ("KeyW", "KeyD", "ArrowRight"):
        try:
            page.keyboard.down(key)
            page.wait_for_timeout(160)
            page.keyboard.up(key)
        except Exception:
            pass

    for _ in range(5):
        page.mouse.wheel(0, 140)
        page.wait_for_timeout(60)

    rem = duration_s - (time.monotonic() - t0)
    if rem > 0.1:
        page.wait_for_timeout(int(rem * 1000))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, help="Path to voxel-race config JSON")
    ap.add_argument("--tag", required=True, help="Output tag e.g. 8w or 16w_max_slo")
    ap.add_argument("--out-dir", required=True, help="Directory for MP4s, contact sheets, and snapshots")
    ap.add_argument("--json-out", required=True, help="Path to write calibrated JSON receipt")
    ap.add_argument("--tour-worlds", type=int, default=8, help="Max worlds in Act II tour (8 for 8W, 14 for 16W)")
    ap.add_argument("--tour-per-world-s", type=float, default=8.5, help="Seconds per world in Act II")
    ap.add_argument("--act1-target-s", type=float, default=50.0, help="Target Act I duration in X social cut")
    ap.add_argument("--timeout-s", type=int, default=900, help="Max race wall timeout")
    args = ap.parse_args()

    ffmpeg = find_bin(FFMPEG_CANDIDATES, "ffmpeg")
    ffprobe = find_bin(FFPROBE_CANDIDATES, "ffprobe")

    cfg_path = Path(args.config).resolve()
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    port = int(cfg.get("port", 7090))
    n_lanes = len(cfg.get("lanes", []))
    base_url = f"http://127.0.0.1:{port}"

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = out_dir / "_raw_video"
    worlds_dir = out_dir / "worlds"
    if raw_dir.exists():
        shutil.rmtree(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    worlds_dir.mkdir(parents=True, exist_ok=True)

    # Start voxel-race server
    srv_log = (out_dir / f"voxel_server_{args.tag}.log").open("w", encoding="utf-8")
    srv = subprocess.Popen(
        ["node", str(VOXEL_DIR / "server.mjs"), "--config", str(cfg_path)],
        cwd=str(VOXEL_DIR),
        stdout=srv_log,
        stderr=subprocess.STDOUT,
    )

    try:
        # Wait for voxel-race HTTP ready
        for _ in range(40):
            try:
                snap = http_json(f"{base_url}/api/snapshot")
                if snap:
                    break
            except Exception:
                time.sleep(0.3)
        else:
            raise RuntimeError("voxel-race server did not come ready")

        print(f"[{args.tag}] voxel-race live on {base_url} ({n_lanes} lanes)", flush=True)

        launch_args = [
            "--use-gl=angle",
            "--use-angle=d3d11",
            "--enable-webgl",
            "--ignore-gpu-blocklist",
            "--disable-background-timer-throttling",
            "--disable-renderer-backgrounding",
        ]

        act1_webm: Path | None = None
        act2_webm: Path | None = None
        act3_webm: Path | None = None
        run_dir: Path | None = None
        results_data: dict[str, Any] = {}

        with sync_playwright() as p:
            browser = None
            for ch in ("chrome", "msedge", None):
                try:
                    kw = {"headless": True, "args": launch_args}
                    browser = p.chromium.launch(channel=ch, **kw) if ch else p.chromium.launch(**kw)
                    print(f"[{args.tag}] Launched browser channel={ch or 'bundled'}", flush=True)
                    break
                except Exception:
                    continue
            if browser is None:
                raise RuntimeError("No Chrome/Edge/Chromium browser available for Playwright")

            # ---------------- ACT I: Parallel Matrix Build ----------------
            ctx1 = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                record_video_dir=str(raw_dir / "act1"),
                record_video_size={"width": 1920, "height": 1080},
            )
            page1 = ctx1.new_page()
            page1.goto(f"{base_url}/?rec&boardDelay=manual", wait_until="domcontentloaded", timeout=30000)
            page1.wait_for_timeout(1500)

            http_json(f"{base_url}/api/start", method="POST")
            print(f"[{args.tag}] Race started! Recording Act I (1920x1080)...", flush=True)

            t_race0 = time.monotonic()
            last_done = -1
            while True:
                snap = http_json(f"{base_url}/api/snapshot")
                done_n = sum(1 for l in snap.get("lanes", []) if l.get("done"))
                if done_n != last_done:
                    last_done = done_n
                    print(
                        f"[{args.tag}] t={time.monotonic()-t_race0:5.1f}s | done={done_n}/{n_lanes} | "
                        f"phase={snap.get('phase')} | peak={snap.get('aggPeak', 0):.1f} t/s",
                        flush=True,
                    )
                if snap.get("phase") == "finished":
                    run_dir = Path(snap["runDir"])
                    break
                if time.monotonic() - t_race0 > args.timeout_s:
                    raise TimeoutError(f"Voxel race {args.tag} timed out after {args.timeout_s}s")
                time.sleep(1.5)

            # Hold finished live 3D matrix for 4.5s cleanly (no board overlay!)
            page1.wait_for_timeout(4500)
            v1 = page1.video
            ctx1.close()
            act1_webm = Path(v1.path())
            print(f"[{args.tag}] Act I captured -> {act1_webm.name}", flush=True)

            # Load calibrated race-results.json
            res_file = run_dir / "race-results.json"
            if not res_file.exists():
                res_file = run_dir / "results.json"
            results_data = json.loads(res_file.read_text(encoding="utf-8"))
            lane_rows = results_data.get("lanes", [])
            # Attach exact display name from config
            cfg_lanes = cfg.get("lanes", [])
            for idx, lr in enumerate(lane_rows):
                lr["name"] = cfg_lanes[idx].get("name", lr["world"]) if idx < len(cfg_lanes) else lr["world"]

            # ---------------- Score & Snapshot ALL Worlds Full-Res (1920x1080) ----------------
            ctx_eval = browser.new_context(viewport={"width": 1920, "height": 1080})
            scored_worlds: list[dict[str, Any]] = []
            for lr in lane_rows:
                i = lr["lane"]
                wslug = lr["world"]
                html_path = run_dir / f"lane-{i}-{wslug}" / wslug / "index.html"
                preview_url = f"{base_url}/preview/{i}/{wslug}/index.html"
                entry = dict(lr)
                entry["built"] = html_path.exists() and html_path.stat().st_size > 500
                entry["preview_url"] = preview_url
                entry["console_errors"] = 0
                entry["page_errors"] = 0
                entry["canvas_found"] = False
                entry["entropy"] = 0.0
                entry["non_dark_ratio"] = 0.0
                entry["fps"] = 0.0
                entry["rich_webgl"] = False
                entry["snapshot_path"] = ""

                if entry["built"]:
                    pg = ctx_eval.new_page()
                    c_errs: list[str] = []
                    p_errs: list[str] = []
                    pg.on("console", lambda m: c_errs.append(m.text) if m.type == "error" else None)
                    pg.on("pageerror", lambda e: p_errs.append(str(e)))
                    try:
                        pg.goto(preview_url, wait_until="domcontentloaded", timeout=20000)
                        pg.wait_for_timeout(1800)
                        metrics = pg.evaluate(
                            """async () => {
                              const cvs = document.querySelector('canvas');
                              if (!cvs) return { canvas: false, fps: 0 };
                              let frames = 0;
                              const t0 = performance.now();
                              await new Promise(resolve => {
                                function step(now) {
                                  frames++;
                                  if (now - t0 >= 750) resolve();
                                  else requestAnimationFrame(step);
                                }
                                requestAnimationFrame(step);
                              });
                              const dt = (performance.now() - t0) / 1000;
                              return { canvas: cvs.width > 100 && cvs.height > 100, fps: Math.round((frames / Math.max(dt, 0.1)) * 10) / 10 };
                            }"""
                        )
                        entry["canvas_found"] = bool(metrics.get("canvas"))
                        entry["fps"] = float(metrics.get("fps", 0.0))
                        snap_path = worlds_dir / f"world_{i:02d}_{wslug}.png"
                        pg.screenshot(path=str(snap_path))
                        ent, cov = image_entropy_and_coverage(snap_path)
                        entry["entropy"] = ent
                        entry["non_dark_ratio"] = cov
                        entry["snapshot_path"] = str(snap_path)
                        entry["console_errors"] = len(c_errs)
                        entry["page_errors"] = len(p_errs)
                        entry["rich_webgl"] = (
                            entry["canvas_found"]
                            and entry["page_errors"] == 0
                            and entry["entropy"] >= 3.0
                            and entry["non_dark_ratio"] >= 0.25
                        )
                    except Exception as exc:
                        entry["eval_error"] = str(exc)
                    finally:
                        pg.close()

                entry["quality_score"] = round(
                    (10.0 if entry["rich_webgl"] else 0.0)
                    + entry["entropy"] * 2.0
                    + min(entry["fps"], 60.0) / 15.0
                    + min((entry.get("fileBytes") or 0) / 8000.0, 4.0)
                    - entry["page_errors"] * 5.0
                    - entry["console_errors"] * 1.0,
                    2,
                )
                scored_worlds.append(entry)
                print(
                    f"  world #{i:02d} ({entry['name']:26s}) | built={entry['built']} webgl={entry['rich_webgl']} "
                    f"ent={entry['entropy']:.2f} cov={entry['non_dark_ratio']:.2f} fps={entry['fps']:.1f} "
                    f"err={entry['page_errors']}/{entry['console_errors']} score={entry['quality_score']}",
                    flush=True,
                )
            ctx_eval.close()

            # Select tour worlds: all built worlds on 8W; Top 12 + 2 median on 16W
            built_worlds = [w for w in scored_worlds if w["built"]]
            if len(built_worlds) <= args.tour_worlds:
                tour_list = sorted(built_worlds, key=lambda x: x["lane"])
            else:
                ranked = sorted(built_worlds, key=lambda x: x["quality_score"], reverse=True)
                top_n = max(1, args.tour_worlds - 2)
                top_set = ranked[:top_n]
                rest = ranked[top_n:]
                mid = len(rest) // 2
                med_pick = rest[max(0, mid - 1) : max(0, mid - 1) + 2]
                tour_list = top_set + med_pick

            # ---------------- ACT II: Full-Screen (1920x1080) Interactive World Tour ----------------
            ctx2 = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                record_video_dir=str(raw_dir / "act2"),
                record_video_size={"width": 1920, "height": 1080},
            )
            page2 = ctx2.new_page()
            print(f"[{args.tag}] Recording Act II Full-Screen Tour ({len(tour_list)} worlds @ ~{args.tour_per_world_s}s each)...", flush=True)
            for w in tour_list:
                run_interactive_world_visit(page2, w["preview_url"], w, args.tour_per_world_s)
            v2 = page2.video
            ctx2.close()
            act2_webm = Path(v2.path())
            print(f"[{args.tag}] Act II captured -> {act2_webm.name}", flush=True)

            # ---------------- ACT III: Verified Scorecard Hold (10s @ 1x) ----------------
            ctx3 = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                record_video_dir=str(raw_dir / "act3"),
                record_video_size={"width": 1920, "height": 1080},
            )
            page3 = ctx3.new_page()
            page3.goto(f"{base_url}/?rec&boardDelay=manual", wait_until="domcontentloaded", timeout=30000)
            page3.wait_for_timeout(1200)
            page3.evaluate("() => { if (typeof showBoard === 'function') showBoard(); }")
            page3.wait_for_timeout(10000)
            v3 = page3.video
            ctx3.close()
            act3_webm = Path(v3.path())
            print(f"[{args.tag}] Act III captured -> {act3_webm.name}", flush=True)

            browser.close()

        # ---------------- Contact Sheets (5K & 2K) ----------------
        total_out_toks = sum(int(w.get("outputTokens", 0) or 0) for w in scored_worlds)
        wall_s = float(results_data.get("wallSeconds", 0.0) or 0.0)
        cal_avg_tps = round(total_out_toks / max(wall_s, 0.1), 1)
        pk_tps = float(results_data.get("peakAggregateTokPerSec", 0.0) or 0.0)
        built_n = sum(1 for w in scored_worlds if w["built"])
        webgl_n = sum(1 for w in scored_worlds if w["rich_webgl"])

        cs_title = f"QWEN4-35B-A3B · {n_lanes}-WORLD VOXEL RACE (RTX 5090 LAPTOP 24GB)"
        cs_sub = (
            f"{built_n}/{n_lanes} Built · {webgl_n}/{n_lanes} Rich WebGL · Wall {wall_s:.1f}s · "
            f"Calibrated {cal_avg_tps:.1f} avg / {pk_tps:.1f} pk tok/s · {total_out_toks:,} exact output tokens"
        )
        sheet_5k = out_dir / f"voxel_{args.tag}_contact_5k.png"
        sheet_2k = out_dir / f"voxel_{args.tag}_contact_2k.png"
        build_contact_sheet(scored_worlds, sheet_5k, 5120, 2880, cs_title, cs_sub)
        build_contact_sheet(scored_worlds, sheet_2k, 2560, 1440, cs_title, cs_sub)
        print(f"[{args.tag}] Contact sheets saved -> 5K ({sheet_5k.stat().st_size//1024} KB), 2K ({sheet_2k.stat().st_size//1024} KB)", flush=True)

        # ---------------- FFmpeg Dual-MP4 Assembly (Master 1x + X Social Cut) ----------------
        d1 = media_duration(ffprobe, act1_webm)
        d2 = media_duration(ffprobe, act2_webm)
        d3 = media_duration(ffprobe, act3_webm)
        speed_factor = max(1.0, d1 / max(args.act1_target_s, 10.0))
        pts_mult = 1.0 / speed_factor

        master_mp4 = out_dir / f"voxel_{args.tag}_master_1x.mp4"
        social_mp4 = out_dir / f"voxel_{args.tag}_x_social_cut.mp4"

        def encode_concat(pts1: float, dest: Path, crf: int) -> None:
            fc = (
                f"[0:v]setpts={pts1:.6f}*PTS,scale=1920:1080:flags=lanczos,fps=60,format=yuv420p[v0];"
                f"[1:v]setpts=PTS-STARTPTS,scale=1920:1080:flags=lanczos,fps=60,format=yuv420p[v1];"
                f"[2:v]setpts=PTS-STARTPTS,scale=1920:1080:flags=lanczos,fps=60,format=yuv420p[v2];"
                f"[v0][v1][v2]concat=n=3:v=1:a=0[vout]"
            )
            cmd = [
                ffmpeg,
                "-y",
                "-i", str(act1_webm),
                "-i", str(act2_webm),
                "-i", str(act3_webm),
                "-filter_complex", fc,
                "-map", "[vout]",
                "-c:v", "libx264",
                "-preset", "medium",
                "-crf", str(crf),
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                str(dest),
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

        print(f"[{args.tag}] Encoding Master 1x MP4 (Act I {d1:.1f}s + Act II {d2:.1f}s + Act III {d3:.1f}s)...", flush=True)
        encode_concat(1.0, master_mp4, crf=20)

        print(f"[{args.tag}] Encoding X Social Cut MP4 (Act I {d1:.1f}s -> {d1*pts_mult:.1f}s @ {speed_factor:.2f}x + Act II {d2:.1f}s + Act III {d3:.1f}s)...", flush=True)
        encode_concat(pts_mult, social_mp4, crf=21)

        m_dur = round(media_duration(ffprobe, master_mp4), 2)
        s_dur = round(media_duration(ffprobe, social_mp4), 2)
        m_mb = round(master_mp4.stat().st_size / (1024 * 1024), 2)
        s_mb = round(social_mp4.stat().st_size / (1024 * 1024), 2)

        # Clean up raw webm scratch
        shutil.rmtree(raw_dir, ignore_errors=True)

        summary = {
            "schema": "bonelli-voxel-showcase/1.0",
            "tag": args.tag,
            "model": cfg.get("model"),
            "label": cfg.get("label"),
            "thinking": cfg.get("thinking"),
            "n_worlds": n_lanes,
            "built_count": built_n,
            "rich_webgl_count": webgl_n,
            "wall_seconds": round(wall_s, 2),
            "total_output_tokens": total_out_toks,
            "calibrated_avg_agg_tok_s": cal_avg_tps,
            "peak_agg_tok_s": round(pk_tps, 1),
            "act1_raw_s": round(d1, 2),
            "act1_speedup_x": round(speed_factor, 2),
            "act2_tour_worlds": len(tour_list),
            "act2_tour_s": round(d2, 2),
            "act3_scorecard_s": round(d3, 2),
            "deliverables": {
                "master_1x_mp4": {"file": master_mp4.name, "resolution": "1920x1080", "fps": 60, "duration_s": m_dur, "size_mb": m_mb},
                "x_social_cut_mp4": {"file": social_mp4.name, "resolution": "1920x1080", "fps": 60, "duration_s": s_dur, "size_mb": s_mb},
                "contact_sheet_5k": {"file": sheet_5k.name, "resolution": "5120x2880", "size_kb": round(sheet_5k.stat().st_size / 1024, 1)},
                "contact_sheet_2k": {"file": sheet_2k.name, "resolution": "2560x1440", "size_kb": round(sheet_2k.stat().st_size / 1024, 1)},
            },
            "worlds": [
                {
                    "lane": w["lane"],
                    "world": w["world"],
                    "name": w["name"],
                    "built": w["built"],
                    "rich_webgl": w["rich_webgl"],
                    "output_tokens": w.get("outputTokens", 0),
                    "seconds": round(w["seconds"], 2) if w.get("seconds") is not None else None,
                    "avg_decode_tok_s": w.get("avgDecodeTokPerSec"),
                    "peak_tok_s": w.get("peakTokPerSec"),
                    "file_bytes": w.get("fileBytes"),
                    "entropy": w["entropy"],
                    "non_dark_ratio": w["non_dark_ratio"],
                    "fps": w["fps"],
                    "page_errors": w["page_errors"],
                    "console_errors": w["console_errors"],
                    "quality_score": w["quality_score"],
                    "in_tour": any(t["lane"] == w["lane"] for t in tour_list),
                }
                for w in scored_worlds
            ],
        }
        jout = Path(args.json_out)
        jout.parent.mkdir(parents=True, exist_ok=True)
        jout.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(
            f"\n[{args.tag}] DONE! {built_n}/{n_lanes} built ({webgl_n}/{n_lanes} rich WebGL) | "
            f"wall={wall_s:.1f}s | {total_out_toks:,} tok | {cal_avg_tps:.1f} avg / {pk_tps:.1f} pk tok/s | "
            f"Master={m_dur:.1f}s ({m_mb} MB) | Social={s_dur:.1f}s ({s_mb} MB)",
            flush=True,
        )
        return 0
    finally:
        try:
            srv.terminate()
            srv.wait(timeout=5)
        except Exception:
            try:
                srv.kill()
            except Exception:
                pass
        srv_log.close()


if __name__ == "__main__":
    raise SystemExit(main())
