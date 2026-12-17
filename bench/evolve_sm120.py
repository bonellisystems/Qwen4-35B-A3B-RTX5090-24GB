#!/usr/bin/env python3
"""Tier 6 Autonomous NVML Kernel & L2 Residency Evolution Harness for RTX 5090 Laptop 24 GB (sm_120).

Evaluates Basalt sm_120 engine knobs across isolated A/B ablations and multi-round evolution while
continuously sampling NVML (power draw, SM/mem clocks, temp, VRAM) to optimize BOTH decode tok/s
AND sustained energy efficiency (tok/J = tok/s/W) under the 175 W Dynamic Boost envelope.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any


class NvmlSampler:
    """Background 500ms nvidia-smi sampler with near-zero CPU footprint."""

    def __init__(self, interval_s: float = 0.5):
        self.interval_s = interval_s
        self._stop = threading.Event()
        self.samples: list[dict[str, float]] = []
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop.clear()
        self.samples.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> dict[str, float]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        if not self.samples:
            return {"samples": 0}
        # Trim idle model-load tail/head: keep active samples with power >= 75 W (or top 60% by power)
        active = [s for s in self.samples if s["power_w"] >= 75.0]
        if len(active) < 3:
            active = sorted(self.samples, key=lambda s: s["power_w"], reverse=True)[: max(1, len(self.samples) // 2)]
        return {
            "samples": len(self.samples),
            "active_samples": len(active),
            "mean_power_w": round(sum(s["power_w"] for s in active) / len(active), 2),
            "peak_power_w": round(max(s["power_w"] for s in self.samples), 2),
            "mean_sm_mhz": round(sum(s["sm_mhz"] for s in active) / len(active), 1),
            "mean_mem_mhz": round(sum(s["mem_mhz"] for s in active) / len(active), 1),
            "peak_temp_c": round(max(s["temp_c"] for s in self.samples), 1),
            "peak_vram_mib": round(max(s["vram_mib"] for s in self.samples), 1),
        }

    def _loop(self) -> None:
        cmd = [
            "nvidia-smi",
            "--query-gpu=power.draw,clocks.gr,clocks.mem,temperature.gpu,memory.used",
            "--format=csv,noheader,nounits",
        ]
        while not self._stop.is_set():
            try:
                out = subprocess.check_output(cmd, text=True, timeout=2.0).strip().splitlines()[0]
                parts = [float(x.strip()) for x in out.split(",")]
                if len(parts) == 5:
                    self.samples.append({
                        "t": time.time(),
                        "power_w": parts[0],
                        "sm_mhz": parts[1],
                        "mem_mhz": parts[2],
                        "temp_c": parts[3],
                        "vram_mib": parts[4],
                    })
            except Exception:
                pass
            self._stop.wait(self.interval_s)


def run_candidate(
    bench_exe: Path,
    model: Path,
    name: str,
    exp_flags: list[str],
    env_extra: dict[str, str],
    tests: str = "conv,struct,prose,grammar",
    prefill: str = "",
    seed: int = 42,
) -> dict[str, Any]:
    cmd = [
        str(bench_exe),
        "--model", str(model),
        "-t", tests,
        "-r", "1",
        "--seed", str(seed),
        "-o", "json",
    ]
    if prefill:
        cmd.extend(["-p", prefill])
    cmd.extend([
        "--",
        "--kv", "int8",
        "--max-context", "524288",
        "--ple-io", "direct",
        "--ple-row-cache", "4194304",
        "--resident-experts",
        "--resident-budget-gib", "8",
        "--prefill", "auto:32768",
    ])
    for fl in exp_flags:
        cmd.extend(["--exp", fl])

    env = os.environ.copy()
    env.update(env_extra)

    sampler = NvmlSampler(0.5)
    t0 = time.perf_counter()
    sampler.start()
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=360)
    nvml = sampler.stop()
    wall_s = round(time.perf_counter() - t0, 2)

    rec: dict[str, Any] = {
        "name": name,
        "exp_flags": exp_flags,
        "env": env_extra,
        "returncode": proc.returncode,
        "wall_s": wall_s,
        "nvml": nvml,
    }
    if proc.returncode != 0:
        rec["stderr_tail"] = (proc.stderr or "")[-600:]
        return rec

    try:
        data = json.loads(proc.stdout)
    except Exception as exc:
        rec["parse_error"] = str(exc)
        rec["stdout_tail"] = (proc.stdout or "")[-400:]
        return rec

    results = data.get("results") or []
    by_test = {r["test"]: r for r in results}
    # Standard 3-fixture token-weighted decode (conv + struct + prose)
    tot_tok = sum(by_test[t]["tokens"] for t in ("tg conv", "tg struct", "tg prose") if t in by_test)
    tot_ms = sum(by_test[t]["decode_ms"] for t in ("tg conv", "tg struct", "tg prose") if t in by_test)
    weighted = round(tot_tok / (tot_ms / 1000.0), 2) if tot_ms > 0 else 0.0
    mean_w = nvml.get("mean_power_w", 0.0) or 0.0
    tok_per_j = round(weighted / mean_w, 3) if mean_w > 0 else 0.0

    rec["commit"] = data.get("commit")
    rec["weighted_decode_tps"] = weighted
    rec["tok_per_joule"] = tok_per_j
    rec["vram_free_mib"] = int((data.get("engine_info") or {}).get("vram_free_mib", 0))
    rec["fixtures"] = {}
    for r in results:
        t = r["test"]
        if t.startswith("tg "):
            ms_w = float(r.get("ms_per_window", 0.0))
            ver_ms = float(r.get("mix_verify_ms", 0.0))
            rec["fixtures"][t] = {
                "tok_s": round(float(r["tok_s"]), 2),
                "accept_pct": round(float(r.get("acceptance_pct", 0.0)), 2),
                "draft_len": round(float(r.get("mean_draft_len", 0.0)), 3),
                "ms_per_window": round(ms_w, 3),
                "mix_verify_ms": round(ver_ms, 3),
                "draft_overhead_ms": round(ms_w - ver_ms, 3),
                "verify_t1_ms": (r.get("verify_ms_by_t") or {}).get("1"),
                "verify_t8_ms": (r.get("verify_ms_by_t") or {}).get("8"),
            }
        elif t.startswith("pp"):
            rec["fixtures"][t] = {
                "engine_tok_s": round(float(r.get("engine_tok_s", 0.0)), 1),
                "wall_tok_s": round(float(r.get("wall_tok_s", 0.0)), 1),
            }
    return rec


def main() -> int:
    ap = argparse.ArgumentParser(description="Tier 6 Autonomous NVML sm_120 Evolution Sweep")
    ap.add_argument("--bench", required=True, help="Path to basalt-bench.exe")
    ap.add_argument("--model", required=True, help="Path to .basalt model")
    ap.add_argument("--out", required=True, help="Output JSON file")
    args = ap.parse_args()

    bench = Path(args.bench)
    model = Path(args.model)
    out_path = Path(args.out)

    # Structured ablation + L2/prefill/spec evolution matrix
    candidates: list[tuple[str, list[str], dict[str, str]]] = [
        ("01_overlord_default_l2_drafthead36", ["dflash2_nvfp4=1", "df_compact_head=1", "df_solo_graph=1", "df_commit_graph=1", "l2_persist_target=1", "l2_persist_mib=36"], {"BASALT_SAM": "1"}),
        ("02_ablate_no_l2_persist", ["dflash2_nvfp4=1", "df_compact_head=1", "df_solo_graph=1", "df_commit_graph=1", "l2_persist_target=0", "l2_persist_mib=0"], {"BASALT_SAM": "1"}),
        ("03_l2_target1_40mib_max", ["dflash2_nvfp4=1", "df_compact_head=1", "df_solo_graph=1", "df_commit_graph=1", "l2_persist_target=1", "l2_persist_mib=40"], {"BASALT_SAM": "1"}),
        ("04_l2_target2_dfweights40", ["dflash2_nvfp4=1", "df_compact_head=1", "df_solo_graph=1", "df_commit_graph=1", "l2_persist_target=2", "l2_persist_mib=40"], {"BASALT_SAM": "1"}),
        ("05_l2_target3_gdnstate40", ["dflash2_nvfp4=1", "df_compact_head=1", "df_solo_graph=1", "df_commit_graph=1", "l2_persist_target=3", "l2_persist_mib=40"], {"BASALT_SAM": "1"}),
        ("06_l2_target4_arena36", ["dflash2_nvfp4=1", "df_compact_head=1", "df_solo_graph=1", "df_commit_graph=1", "l2_persist_target=4", "l2_persist_mib=36"], {"BASALT_SAM": "1"}),
        ("07_hc_pf_next_on", ["dflash2_nvfp4=1", "df_compact_head=1", "df_solo_graph=1", "df_commit_graph=1", "l2_persist_target=1", "l2_persist_mib=40", "hc_pf_next=1"], {"BASALT_SAM": "1"}),
        ("08_hc_pf_next_head_pf16", ["dflash2_nvfp4=1", "df_compact_head=1", "df_solo_graph=1", "df_commit_graph=1", "l2_persist_target=1", "l2_persist_mib=40", "hc_pf_next=1", "head_pf=16"], {"BASALT_SAM": "1"}),
        ("09_commit_early_on", ["dflash2_nvfp4=1", "df_compact_head=1", "df_solo_graph=1", "df_commit_graph=1", "l2_persist_target=1", "l2_persist_mib=40", "commit_early=1"], {"BASALT_SAM": "1"}),
        ("10_sam_off_ablation", ["dflash2_nvfp4=1", "df_compact_head=1", "df_solo_graph=1", "df_commit_graph=1", "l2_persist_target=1", "l2_persist_mib=40"], {"BASALT_SAM": "0"}),
    ]

    runs: list[dict[str, Any]] = []
    for name, flags, env_extra in candidates:
        print(f"\n=== [{name}] flags={flags} env={env_extra} ===", flush=True)
        rec = run_candidate(bench, model, name, flags, env_extra)
        runs.append(rec)
        if rec["returncode"] == 0:
            fx = rec["fixtures"]
            print(
                f"  -> weighted={rec['weighted_decode_tps']} tok/s | "
                f"conv={fx.get('tg conv',{}).get('tok_s')} struct={fx.get('tg struct',{}).get('tok_s')} "
                f"prose={fx.get('tg prose',{}).get('tok_s')} grammar={fx.get('tg grammar',{}).get('tok_s')} | "
                f"draft_oh(struct)={fx.get('tg struct',{}).get('draft_overhead_ms')} ms | "
                f"tok/J={rec['tok_per_joule']} ({rec['nvml'].get('mean_power_w')} W, "
                f"peakVRAM={rec['nvml'].get('peak_vram_mib')} MiB, freeVRAM={rec['vram_free_mib']} MiB)",
                flush=True,
            )
        else:
            print(f"  -> FAILED rc={rec['returncode']}: {rec.get('stderr_tail','')[:240]}", flush=True)

        # Persist incrementally after every generation
        valid = [r for r in runs if r["returncode"] == 0]
        valid_sorted = sorted(valid, key=lambda r: (-r["weighted_decode_tps"], -r["tok_per_joule"]))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps({"runs": runs, "ranked": [r["name"] for r in valid_sorted]}, indent=2), encoding="utf-8")

    valid = [r for r in runs if r["returncode"] == 0]
    if valid:
        best = max(valid, key=lambda r: r["weighted_decode_tps"])
        print(f"\n=== WINNER: {best['name']} ({best['weighted_decode_tps']} tok/s, {best['tok_per_joule']} tok/J) ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
