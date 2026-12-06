"""Tier 2 Dreaming (Default, Zero Downtime):
  1. Hot-prefix routing hint calibration & atomic hot-reload into qwen4_router.py
  2. Live DFlash2 structured decode speed canary on RTX 5090 Laptop (24 GB)
  3. RTX 5090 175 W NVPCF / GDDR7 power & thermal guard (catches 95 W cap regressions)
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any


def check_rtx5090_power_health(min_enforced_w: float = 150.0) -> dict[str, Any]:
    """Audit RTX 5090 Laptop 175 W NVPCF enforced limit, GDDR7 clocks, VRAM, and thermals."""
    info: dict[str, Any] = {
        "gpu_name": None,
        "enforced_w": None,
        "max_w": None,
        "nvpcf_175w_ok": None,
        "sm_mhz": None,
        "mem_mhz": None,
        "temp_c": None,
        "vram_used_mib": None,
        "vram_total_mib": None,
    }
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,enforced.power.limit,power.max_limit,clocks.current.graphics,clocks.current.memory,temperature.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        if out:
            p = [x.strip() for x in out.splitlines()[0].split(",")]
            if len(p) >= 8:
                enforced = float(p[1])
                max_w = float(p[2])
                info.update({
                    "gpu_name": p[0],
                    "enforced_w": enforced,
                    "max_w": max_w,
                    "nvpcf_175w_ok": enforced >= min_enforced_w,
                    "sm_mhz": int(float(p[3])),
                    "mem_mhz": int(float(p[4])),
                    "temp_c": int(float(p[5])),
                    "vram_used_mib": int(float(p[6])),
                    "vram_total_mib": int(float(p[7])),
                })
    except Exception as exc:
        info["error"] = str(exc)
    return info


def run_dflash2_canary(target_url: str, model: str, timeout: float = 45.0) -> dict[str, Any]:
    """Run a fast structured-JSON canary to verify live DFlash2 acceptance & decode throughput."""
    body = json.dumps({
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": 'Return a JSON array of objects [{"id": 1, "sq": 1}, ...] for id 1..25. Return only valid JSON.',
            }
        ],
        "max_tokens": 320,
        "temperature": 0.0,
        "reasoning_effort": "off",
        "chat_template_kwargs": {"enable_thinking": False, "reasoning_effort": "off"},
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{target_url.rstrip('/')}/v1/chat/completions",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            obj = json.loads(r.read().decode("utf-8", "replace"))
        dt_s = max(time.perf_counter() - t0, 1e-3)
        u = obj.get("usage") or {}
        toks = int(u.get("completion_tokens", 0))
        content = (((obj.get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
        timings = obj.get("timings") or {}
        srv_tps = timings.get("predicted_per_second")
        return {
            "ok": toks > 20 and "[" in content,
            "completion_tokens": toks,
            "tok_s": round(float(srv_tps), 1) if srv_tps else round(toks / dt_s, 1),
            "wall_tok_s": round(toks / dt_s, 1),
            "elapsed_s": round(dt_s, 3),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def run_tier2(cfg: dict[str, Any], dry_run: bool = False) -> dict[str, Any]:
    t0 = time.perf_counter()
    paths = cfg["paths"]
    t2_cfg = cfg.get("tier2", {})
    cluster = cfg.get("cluster", {})
    mem_dir = Path(os.path.expanduser(paths["memory_dir"]))
    drafter_dir = Path(os.path.expanduser(paths["state_dir"])) / "drafter"
    router_url = str(cluster.get("router_url", "http://127.0.0.1:8090"))
    model = str(cluster.get("model_alias", "qwen4-35b-a3b"))
    num_backends = int(cluster.get("num_backends", cluster.get("num_sparks", 1)))
    min_canary_tps = float(t2_cfg.get("min_canary_tok_s", 250.0))
    min_enforced_w = float(t2_cfg.get("min_enforced_power_w", 150.0))

    hot_file = mem_dir / "hot_prefixes.json"
    hot_prefixes = json.loads(hot_file.read_text(encoding="utf-8")) if hot_file.is_file() else []
    prefix_pins = {
        str(hp["prefix_hash"]): idx % max(1, num_backends)
        for idx, hp in enumerate(hot_prefixes)
        if hp.get("prefix_hash")
    }

    canary = run_dflash2_canary(router_url, model) if t2_cfg.get("run_canary", True) else {"ok": True, "skipped": True}
    power_info = check_rtx5090_power_health(min_enforced_w=min_enforced_w)

    hints = {
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "num_backends": num_backends,
        "prefix_pins": prefix_pins,
        "canary": canary,
        "power_health": power_info,
    }

    reloaded = False
    promoted = False
    canary_pass = bool(canary.get("ok")) and (
        canary.get("skipped") or float(canary.get("tok_s", 0.0)) >= min_canary_tps
    )

    if not dry_run and canary_pass:
        drafter_dir.mkdir(parents=True, exist_ok=True)
        active = drafter_dir / "router_hints.json"
        if active.is_file():
            stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
            shutil.copy2(active, drafter_dir / f"router_hints_prev_{stamp}.json")
        tmp = drafter_dir / "router_hints.json.tmp"
        tmp.write_text(json.dumps(hints, indent=2), encoding="utf-8")
        os.replace(tmp, active)
        promoted = True
        try:
            req = urllib.request.Request(f"{router_url.rstrip('/')}/v1/dream/reload", data=b"{}", method="POST")
            with urllib.request.urlopen(req, timeout=5.0) as r:
                reloaded = r.status == 200
        except Exception:
            reloaded = False

    return {
        "tier": 2,
        "status": "dry_run_ok" if dry_run else ("ok" if canary_pass else "canary_warn"),
        "downtime_s": 0.0,
        "promoted": promoted,
        "reloaded": reloaded,
        "prefix_pins": len(prefix_pins),
        "canary_tok_s": canary.get("tok_s"),
        "canary_ok": canary.get("ok"),
        "enforced_w": power_info.get("enforced_w"),
        "nvpcf_175w_ok": power_info.get("nvpcf_175w_ok"),
        "gpu_temp_c": power_info.get("temp_c"),
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }
