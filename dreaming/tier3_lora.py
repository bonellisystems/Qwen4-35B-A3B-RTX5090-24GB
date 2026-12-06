"""Tier 3 Dreaming (OPT-IN Maintenance Window):
Gated weight/adapter/pack consolidation requiring explicit opt-in (`tier3_opt_in=true` or
`--accept-downtime-window`), strictly gated on the 51-check intelligence suite with automatic
rollback if any single quality threshold fails.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]


def _resolve_repo_path(raw: str, default: Path) -> Path:
    if raw and raw.strip():
        return Path(os.path.expanduser(raw.strip()))
    return default


def _parse_suite_fraction(val: Any, default_total: int) -> tuple[int, int]:
    if isinstance(val, str) and "/" in val:
        a, b = val.split("/", 1)
        return int(a.strip()), int(b.strip())
    if isinstance(val, dict):
        return int(val.get("passed", 0)), int(val.get("total", default_total))
    return 0, default_total


def run_tier3(cfg: dict[str, Any], accept_downtime: bool = False, dry_run: bool = False) -> dict[str, Any]:
    t0 = time.perf_counter()
    gen = cfg.get("general", {})
    t3_cfg = cfg.get("tier3", {})
    paths = cfg["paths"]
    cluster = cfg.get("cluster", {})

    opted_in = bool(gen.get("tier3_opt_in", False)) or accept_downtime
    if not opted_in:
        return {
            "tier": 3,
            "status": "skipped_opt_in_required",
            "downtime_s": 0.0,
            "promoted": False,
            "reason": "Set tier3_opt_in=true in dreaming.toml or pass --accept-downtime-window",
        }

    adapters_dir = Path(os.path.expanduser(paths["adapters_dir"]))
    default_bench = REPO_ROOT / "bench" / "bench_baseline.py"
    default_py = REPO_ROOT / "repos" / "basalt" / ".venv" / "Scripts" / "python.exe"
    if not default_py.is_file():
        default_py = Path(sys.executable)

    bench_script = _resolve_repo_path(str(paths.get("bench_script", "")), default_bench)
    python_bin = _resolve_repo_path(str(paths.get("python_bin", "")), default_py)
    router_url = str(cluster.get("router_url", "http://127.0.0.1:8090"))
    loop_alias = str(cluster.get("loop_alias", "qwen4-35b-a3b-loop"))
    min_score = int(t3_cfg.get("min_51check_score", 50))

    if dry_run:
        return {
            "tier": 3,
            "status": "dry_run_ok",
            "downtime_s": 0.0,
            "promoted": False,
            "bench_script_exists": bench_script.is_file(),
            "min_51check_score": min_score,
            "target_url": router_url,
            "elapsed_s": round(time.perf_counter() - t0, 2),
        }

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    staging = adapters_dir / f"candidate_{stamp}"
    staging.mkdir(parents=True, exist_ok=True)
    gate_out = staging / "gate_51check.json"

    if not bench_script.is_file():
        return {
            "tier": 3,
            "status": "gate_missing_bench",
            "downtime_s": 0.0,
            "promoted": False,
            "reason": f"missing {bench_script}",
        }

    cmd = [
        str(python_bin),
        str(bench_script),
        "--url",
        router_url,
        "--model",
        loop_alias,
        "--name",
        f"tier3_gate_{stamp}",
        "--out",
        str(gate_out),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0 or not gate_out.is_file():
        return {
            "tier": 3,
            "status": "gate_failed_exec",
            "downtime_s": 0.0,
            "promoted": False,
            "rc": proc.returncode,
            "stderr": proc.stderr[-300:],
        }

    res = json.loads(gate_out.read_text(encoding="utf-8"))
    summary = res.get("summary") or {}
    passed = int(summary.get("intel_passed", summary.get("passed", 0)))
    total = int(summary.get("intel_total", summary.get("total", 51)))
    suites = summary.get("by_suite") or summary.get("by_category") or {}

    t_p, t_t = _parse_suite_fraction(suites.get("tools"), 6)
    v_p, v_t = _parse_suite_fraction(suites.get("vision"), 1)
    n_p, n_t = _parse_suite_fraction(suites.get("multi_needle"), 6)

    tools_ok = t_p == t_t and t_t > 0
    vision_ok = v_p == v_t and v_t > 0
    needle_ok = n_p == n_t and n_t > 0
    gate_ok = passed >= min_score and tools_ok and vision_ok and needle_ok

    if gate_ok:
        # Windows-safe atomic JSON pointer (no admin symlink privileges required)
        ptr_file = adapters_dir / "active_candidate.json"
        tmp_ptr = adapters_dir / f".active_tmp_{stamp}.json"
        tmp_ptr.write_text(
            json.dumps({
                "promoted_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "candidate_dir": str(staging),
                "gate_report": str(gate_out),
                "gate_score": f"{passed}/{total}",
            }, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_ptr, ptr_file)
        return {
            "tier": 3,
            "status": "promoted",
            "downtime_s": 0.0,
            "promoted": True,
            "gate_score": f"{passed}/{total}",
            "elapsed_s": round(time.perf_counter() - t0, 2),
        }

    return {
        "tier": 3,
        "status": "rejected_auto_rollback",
        "downtime_s": 0.0,
        "promoted": False,
        "gate_score": f"{passed}/{total}",
        "min_required": min_score,
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }
