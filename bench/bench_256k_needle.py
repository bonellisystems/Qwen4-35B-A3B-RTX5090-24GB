#!/usr/bin/env python3
"""256K Long-Context Multi-Needle Recall Gate inside 24 GB VRAM (RTX 5090 Laptop)."""
from __future__ import annotations

import argparse
import http.client
import json
import subprocess
import time
import urllib.parse
from pathlib import Path


def nvml_snap() -> dict:
    out = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=memory.used,memory.total,power.draw,enforced.power.limit,clocks.gr,temperature.gpu",
            "--format=csv,noheader,nounits",
        ],
        text=True,
        timeout=5.0,
    ).strip().splitlines()[0]
    p = [x.strip() for x in out.split(",")]
    return {
        "vram_used_mib": int(float(p[0])),
        "vram_total_mib": int(float(p[1])),
        "power_w": float(p[2]),
        "enforced_w": float(p[3]),
        "sm_mhz": int(float(p[4])),
        "temp_c": int(float(p[5])),
    }


def build_haystack(target_tokens: int) -> tuple[str, list[tuple[str, str]]]:
    # ~48 tokens per distinct synthetic log paragraph so tokenizer cannot collapse repeats
    needles = [
        ("ALPHA_NEEDLE", "ORBITAL-QUARTZ-77419"),
        ("BETA_NEEDLE", "COBALT-FERRET-58203"),
        ("GAMMA_NEEDLE", "VELVET-PRISM-91642"),
    ]
    n_blocks = max(30, target_tokens // 46)
    pos_map = {
        int(n_blocks * 0.12): f"CRITICAL ARCHIVE RECORD [{needles[0][0]}]: The secret passkey is {needles[0][1]}.",
        int(n_blocks * 0.50): f"CRITICAL ARCHIVE RECORD [{needles[1][0]}]: The secret passkey is {needles[1][1]}.",
        int(n_blocks * 0.88): f"CRITICAL ARCHIVE RECORD [{needles[2][0]}]: The secret passkey is {needles[2][1]}.",
    }
    topics = ("telemetry", "thermal", "routing", "scheduler", "memory", "kernel", "storage", "network")
    parts: list[str] = []
    for i in range(n_blocks):
        if i in pos_map:
            parts.append(pos_map[i])
        t = topics[i % len(topics)]
        parts.append(
            f"[Entry {i:05d} | subsystem={t} | rack={(i * 7) % 97:02d} | rev={(i * 13) % 899 + 100}] "
            f"Diagnostic sweep completed nominal across sector {(i * 3) % 64} with CRC {(i * 2654435761) & 0xFFFFFF:06x}; "
            f"queue depth {(i * 5) % 31}, latency delta {(i % 19) + 1}.{i % 10}ms, no faults asserted."
        )
    parts.append(
        "\nQuestion: Extract the three exact secret passkeys for ALPHA_NEEDLE, BETA_NEEDLE, and GAMMA_NEEDLE "
        "from the archive above. Reply with ONLY valid JSON: "
        '{"ALPHA_NEEDLE": "...", "BETA_NEEDLE": "...", "GAMMA_NEEDLE": "..."}.'
    )
    return "\n".join(parts), needles


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8090")
    ap.add_argument("--model", default="qwen4-35b-a3b")
    ap.add_argument("--target-tokens", type=int, default=250000)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    prompt, needles = build_haystack(args.target_tokens)
    parsed = urllib.parse.urlparse(args.url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80
    body = json.dumps(
        {
            "model": args.model,
            "stream": True,
            "stream_options": {"include_usage": True},
            "temperature": 0.0,
            "seed": 42,
            "max_tokens": 128,
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "user", "content": prompt}],
        }
    ).encode("utf-8")

    nv_before = nvml_snap()
    t0 = time.perf_counter()
    conn = http.client.HTTPConnection(host, port, timeout=300.0)
    conn.request("POST", "/v1/chat/completions", body=body, headers={"Content-Type": "application/json", "Connection": "close"})
    resp = conn.getresponse()
    if resp.status != 200:
        err = resp.read().decode("utf-8", "replace")[:400]
        raise RuntimeError(f"256K needle failed HTTP {resp.status}: {err}")

    ttft_s = None
    chunks: list[str] = []
    usage: dict = {}
    timings: dict = {}
    buf = b""
    peak_vram = nv_before["vram_used_mib"]
    while True:
        raw = resp.read1(4096) if hasattr(resp, "read1") else resp.read(4096)
        if not raw:
            break
        now = time.perf_counter() - t0
        buf += raw
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            line = line.strip()
            if not line.startswith(b"data: "):
                continue
            pl = line[6:]
            if pl == b"[DONE]":
                continue
            j = json.loads(pl.decode("utf-8", "replace"))
            if j.get("usage"):
                usage = j["usage"]
            if j.get("timings"):
                timings = j["timings"]
            delta = ((j.get("choices") or [{}])[0]).get("delta") or {}
            piece = delta.get("content") or ""
            if piece:
                if ttft_s is None:
                    ttft_s = now
                    nv_mid = nvml_snap()
                    peak_vram = max(peak_vram, nv_mid["vram_used_mib"])
                chunks.append(piece)
    total_s = time.perf_counter() - t0
    conn.close()
    nv_after = nvml_snap()
    peak_vram = max(peak_vram, nv_after["vram_used_mib"])

    txt = "".join(chunks).strip()
    hits = {k: (v in txt) for k, v in needles}
    n_hit = sum(1 for ok in hits.values() if ok)
    prompt_toks = int(usage.get("prompt_tokens") or 0)
    comp_toks = int(usage.get("completion_tokens") or max(1, len(chunks)))
    ttft_s = ttft_s if ttft_s is not None else total_s
    decode_s = max(0.001, total_s - ttft_s)
    prefill_tps = round(prompt_toks / max(0.001, ttft_s), 1)
    decode_tps = round(comp_toks / decode_s, 1)

    res = {
        "prompt_tokens": prompt_toks,
        "completion_tokens": comp_toks,
        "needles_hit": n_hit,
        "needles_total": len(needles),
        "hits": hits,
        "ttft_s": round(ttft_s, 2),
        "total_s": round(total_s, 2),
        "prefill_tps": prefill_tps,
        "decode_tps": decode_tps,
        "peak_vram_mib": peak_vram,
        "vram_total_mib": nv_after["vram_total_mib"],
        "power_w": nv_after["power_w"],
        "sm_mhz": nv_after["sm_mhz"],
        "temp_c": nv_after["temp_c"],
        "timings": timings,
        "response": txt,
    }
    print(
        f"LONG-CTX NEEDLE: {n_hit}/{len(needles)} @ {prompt_toks:,} toks | "
        f"prefill={prefill_tps} tok/s (TTFT={res['ttft_s']}s) | decode={decode_tps} tok/s | "
        f"peakVRAM={peak_vram}/{nv_after['vram_total_mib']} MiB"
    )
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, indent=2), encoding="utf-8")
    return 0 if n_hit == len(needles) else 1


if __name__ == "__main__":
    raise SystemExit(main())
