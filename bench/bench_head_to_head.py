#!/usr/bin/env python3
"""Head-to-head benchmark harness for Strata vs Basalt serving Qwen4-35B-A3B on RTX 5090 Laptop 24 GB."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path


def query_gpu() -> dict:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.total,power.draw,temperature.gpu,clocks.gr,clocks.mem",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        return {
            "vram_used_mib": int(float(parts[0])),
            "vram_total_mib": int(float(parts[1])),
            "power_w": float(parts[2]),
            "temp_c": int(float(parts[3])),
            "sm_mhz": int(float(parts[4])),
            "mem_mhz": int(float(parts[5])),
        }
    except Exception as e:
        return {"error": str(e)}


def make_filler_prompt(target_tokens: int, run_id: str) -> str:
    # Build varied non-repeating technical text so prefix caching & trivial repetition don't skew prefill
    topics = [
        "distributed consensus protocols, Raft leader election timeouts, log compaction snapshots, and quorum replication",
        "GPU warp occupancy, shared memory bank conflicts, tensor core MMA tiling, and Blackwell NVFP4 E2M1 block scaling",
        "hybrid state-space attention combining Gated DeltaNet recurrent updates with sparse top-k block-indexed QSA lookups",
        "compiler register allocation, SSA form dominance frontiers, loop invariant code motion, and instruction scheduling",
        "NVMe queue depth saturation, PCIe Gen5 DMA scatter-gather lists, page cache writeback throttling, and io_uring",
        "cryptographic Merkle audit trees, Ed25519 batch verification, constant-time scalar multiplication, and side channels",
    ]
    # ~22 tokens per sentence
    n_sents = max(10, target_tokens // 22)
    lines = [f"[Bench Run {run_id}] Read the following technical notes carefully and then answer the single question at the end.\n"]
    for i in range(n_sents):
        t = topics[i % len(topics)]
        lines.append(
            f"Note {i:04d} (rev {(i * 37 + 13) % 997}): In subsystem S{i % 64}, engineers analyzed {t} "
            f"under load factor {((i * 19) % 89) + 10}% with latency budget {10 + (i * 7) % 150}us and batch {1 << (i % 6)}."
        )
    needle_val = f"QUANTUM-{run_id[:6].upper()}-4291"
    mid = len(lines) // 2
    lines.insert(mid, f"CRITICAL OVERRIDE RECORD: The exact verification token for this run is {needle_val}.")
    lines.append(
        "\nQuestion: What is the exact verification token mentioned in the CRITICAL OVERRIDE RECORD above? "
        "Reply with ONLY the token string."
    )
    return "\n".join(lines), needle_val


def stream_chat(
    base_url: str,
    model: str,
    messages: list[dict],
    max_tokens: int,
    temperature: float = 0.0,
    top_p: float = 1.0,
    top_k: int = 20,
    thinking: bool = False,
    timeout: float = 300.0,
) -> dict:
    body = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "top_p": top_p,
        "top_k": top_k,
        "stream": True,
        "stream_options": {"include_usage": True},
        "chat_template_kwargs": {
            "enable_thinking": thinking,
            "reasoning_effort": "high" if thinking else "off",
        },
        "reasoning_effort": "high" if thinking else "off",
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    first_tok_t = None
    chunks = 0
    content_parts = []
    reasoning_parts = []
    usage = None
    timings = None
    finish_reason = None

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line or not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                ev = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if "usage" in ev and ev["usage"]:
                usage = ev["usage"]
            if "timings" in ev and ev["timings"]:
                timings = ev["timings"]
            choices = ev.get("choices") or []
            if choices:
                ch = choices[0]
                if ch.get("finish_reason"):
                    finish_reason = ch["finish_reason"]
                delta = ch.get("delta") or {}
                c = delta.get("content") or ""
                r = delta.get("reasoning_content") or delta.get("reasoning") or ""
                if c or r:
                    if first_tok_t is None:
                        first_tok_t = time.perf_counter()
                    chunks += 1
                    if c:
                        content_parts.append(c)
                    if r:
                        reasoning_parts.append(r)

    t_end = time.perf_counter()
    total_s = t_end - t0
    ttft_s = (first_tok_t - t0) if first_tok_t is not None else total_s
    gen_s = (t_end - first_tok_t) if first_tok_t is not None else 0.0

    prompt_toks = (usage or {}).get("prompt_tokens") or (timings or {}).get("prompt_n") or 0
    comp_toks = (usage or {}).get("completion_tokens") or (timings or {}).get("predicted_n") or chunks

    client_decode_tps = ((comp_toks - 1) / gen_s) if (comp_toks > 1 and gen_s > 0) else 0.0
    client_prefill_tps = (prompt_toks / ttft_s) if (prompt_toks > 0 and ttft_s > 0) else 0.0

    server_decode_tps = None
    server_prefill_tps = None
    if timings:
        server_decode_tps = timings.get("predicted_per_second") or timings.get("decode_tps")
        server_prefill_tps = timings.get("prompt_per_second") or timings.get("prefill_tps")

    return {
        "prompt_tokens": prompt_toks,
        "completion_tokens": comp_toks,
        "chunks": chunks,
        "ttft_s": round(ttft_s, 4),
        "gen_s": round(gen_s, 4),
        "total_s": round(total_s, 4),
        "client_decode_tps": round(client_decode_tps, 2),
        "client_prefill_tps": round(client_prefill_tps, 2),
        "server_decode_tps": round(server_decode_tps, 2) if server_decode_tps else None,
        "server_prefill_tps": round(server_prefill_tps, 2) if server_prefill_tps else None,
        "finish_reason": finish_reason,
        "usage": usage,
        "timings": timings,
        "content_preview": "".join(content_parts)[:400],
        "reasoning_chars": len("".join(reasoning_parts)),
        "content_full": "".join(content_parts),
        "gpu_after": query_gpu(),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--model", default="qwen4-35b-a3b")
    ap.add_argument("--out", required=True)
    ap.add_argument("--repeats", type=int, default=2)
    args = ap.parse_args()

    print(f"=== Benchmarking {args.name} at {args.url} ===", flush=True)
    gpu_idle = query_gpu()
    print(f"GPU loaded/idle: {gpu_idle}", flush=True)

    # Warmup
    print("Warmup...", flush=True)
    w = stream_chat(
        args.url,
        args.model,
        [{"role": "user", "content": "Reply with OK."}],
        max_tokens=16,
        temperature=0.0,
        thinking=False,
    )
    print(f"  warmup ok: {w['completion_tokens']} tok in {w['total_s']}s ({w['content_preview']!r})", flush=True)

    results = {
        "name": args.name,
        "url": args.url,
        "model": args.model,
        "gpu_idle": gpu_idle,
        "tests": {},
    }

    decode_suites = [
        (
            "code_greedy",
            False,
            0.0,
            1.0,
            512,
            "Write a complete, production-quality Python module implementing an async token-bucket rate limiter "
            "combined with a thread-safe TTL LRU cache, full type annotations, docstrings, and comprehensive unit tests. "
            "Output code only, no intro.",
        ),
        (
            "prose_greedy",
            False,
            0.0,
            1.0,
            512,
            "Write a detailed, well-structured technical essay explaining how modern hybrid-attention Mixture-of-Experts "
            "language models combine linear recurrent attention layers, sparse top-k attention layers, n-gram embedding "
            "tables, and multi-token prediction heads to enable million-token context windows on consumer GPUs.",
        ),
        (
            "structured_json",
            False,
            0.0,
            1.0,
            512,
            "Generate a valid JSON array of 12 synthetic GPU inference benchmark entries with fields: "
            "id, gpu_name, vram_gb, engine, quant_format, context_len, kv_dtype, decode_tps, prefill_tps, "
            "mtp_acceptance_pct, notes. Output pure JSON only.",
        ),
        (
            "thinking_reasoning",
            True,
            1.0,
            0.95,
            1024,
            "A 24 GB GPU holds 40 MoE layers with 256 experts each. Suppose 30 layers use Gated DeltaNet with fixed "
            "state 2.5 MiB/layer and 10 layers use QSA with 2 KV heads of dim 256 at FP8 (1 byte/elem for K and V). "
            "How many MiB does the KV cache + recurrent state consume at 262,144 tokens, and if model weights take "
            "19,700 MiB, how much headroom remains in 24,137 MiB? Show your exact arithmetic and final answer.",
        ),
    ]

    for test_name, thinking, temp, top_p, max_tok, prompt in decode_suites:
        runs = []
        for r in range(args.repeats):
            salt = uuid.uuid4().hex[:8]
            msg = [{"role": "user", "content": f"[run:{salt}]\n{prompt}"}]
            res = stream_chat(
                args.url,
                args.model,
                msg,
                max_tokens=max_tok,
                temperature=temp,
                top_p=top_p,
                top_k=20,
                thinking=thinking,
            )
            runs.append(res)
            print(
                f"  [{test_name} #{r+1}] {res['completion_tokens']} tok | "
                f"client={res['client_decode_tps']} tok/s | server={res['server_decode_tps']} | "
                f"ttft={res['ttft_s']}s | vram={res['gpu_after'].get('vram_used_mib')} MiB | "
                f"pwr={res['gpu_after'].get('power_w')}W",
                flush=True,
            )
        results["tests"][test_name] = runs

    for pp_label, approx_toks in [("pp2048", 2048), ("pp8192", 8192), ("pp16384", 16384)]:
        run_id = uuid.uuid4().hex[:10]
        prompt, needle = make_filler_prompt(approx_toks, run_id)
        res = stream_chat(
            args.url,
            args.model,
            [{"role": "user", "content": prompt}],
            max_tokens=32,
            temperature=0.0,
            thinking=False,
        )
        hit = needle in res["content_full"]
        res["needle"] = needle
        res["needle_hit"] = hit
        results["tests"][pp_label] = res
        print(
            f"  [{pp_label}] prompt={res['prompt_tokens']} tok | ttft={res['ttft_s']}s | "
            f"client_pp={res['client_prefill_tps']} tok/s | server_pp={res['server_prefill_tps']} | "
            f"needle={'PASS' if hit else 'FAIL'} ({res['content_preview'].strip()!r}) | "
            f"vram={res['gpu_after'].get('vram_used_mib')} MiB",
            flush=True,
        )

    out_path = Path(args.out)
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Saved results to {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
