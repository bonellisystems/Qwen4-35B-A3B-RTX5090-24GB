#!/usr/bin/env python3
"""Canonical Cold Prefill, Warm Prefix-Cache, Post-Prefill Decode & RULER Needle Ladder (4K -> 1M).

Measures exact BPE prompt tokens, Cold Prefill tok/s, TTFT, Post-Prefill Decode tok/s,
RULER Needle Recall, and Warm Prefix-Cache TTFT across 4K..1M on an OpenAI-compatible server.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
import urllib.request
from pathlib import Path
from typing import Any

# Rich, low-compressibility prose paragraphs so BPE tokenization is realistic (~3.8-4.2 chars/tok)
PARAS = [
    "In coastal marine meteorology, barometric gradients across continental shelves generate persistent boundary-layer winds that transport aerosols inland over hundreds of kilometers. Sensor buoys moored along the outer ridge record salinity, dissolved oxygen, and thermocline depth every ninety seconds, relaying telemetry packets over directional microwave links whenever satellite passes are occluded by storm fronts.",
    "Architectural historians analyzing thirteenth-century limestone vaults emphasize how flying buttresses redirect lateral thrust into stepped masonry piers. Core samples extracted from mortar joints reveal regional variations in slaked lime, crushed volcanic pozzolan, and river sand, allowing conservators to date structural repairs independently of municipal guild ledgers.",
    "Modern semiconductor lithography coordinates extreme-ultraviolet mirror assemblies inside ultra-high-vacuum chambers with sub-nanometer interferometric stage feedback. Thermal drift across reticle masks is compensated in real time using finite-element predictive controllers that model absorptive heating across every exposure slit.",
    "High-altitude botanical surveys across glacial moraines document pioneer lichens colonizing freshly exposed granite within three summers of ice retreat. Nitrogen-fixing cyanobacteria establish thin biofilms inside rock micro-fissures, gradually accumulating organic substrate capable of anchoring alpine sedges and dwarf willow shrubs.",
    "Distributed consensus protocols deployed across transoceanic fiber rings must tolerate asymmetric packet queuing and intermittent submarine cable maintenance windows. Lease-based leader election minimizes cross-continent round trips for read-heavy workloads while preserving linearizability during link partitions.",
    "Acoustic oceanographers track seasonal baleen whale migrations using bottom-mounted hydrophone arrays anchored along abyssal plains. Spectral beamforming isolates low-frequency vocalizations propagating through the deep sound channel across basin scales exceeding two thousand kilometers.",
]


def build_prompt(target_tokens: int, seed_tag: str, needle_code: str, chars_per_tok: float = 3.85) -> str:
    salt = hashlib.sha256(f"{seed_tag}:{target_tokens}".encode()).hexdigest()[:12]
    target_chars = int(target_tokens * chars_per_tok)
    chunks: list[str] = [
        f"ARCHIVAL DOCUMENT STREAM [{salt}] — Read carefully and locate the hidden verification token.\n"
    ]
    total = len(chunks[0])
    idx = 0
    needle_inserted = False
    needle_pos = int(target_chars * 0.58)
    while total < target_chars:
        if not needle_inserted and total >= needle_pos:
            nline = f"\n[FIELD RECORD {salt}-N] The verified archival authorization code for depth {target_tokens} is {needle_code}. Remember this exact code.\n"
            chunks.append(nline)
            total += len(nline)
            needle_inserted = True
        p = f"[SEC-{salt}-{idx:05d}] {PARAS[idx % len(PARAS)]}\n"
        chunks.append(p)
        total += len(p)
        idx += 1
    chunks.append(
        f"\nQuestion: First, state the exact verified archival authorization code for depth {target_tokens} from the document above. "
        f"Then write a concise 90-word technical summary synthesizing the main engineering themes observed across the archive."
    )
    return "".join(chunks)


def stream_chat(
    base_url: str,
    model: str,
    prompt: str,
    max_tokens: int,
    thinking: str = "off",
    timeout: float = 900.0,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.0 if thinking == "off" else 1.0,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if thinking == "off":
        body["reasoning_effort"] = "none"
        body["chat_template_kwargs"] = {"enable_thinking": False}
    else:
        body["reasoning_effort"] = thinking
        body["chat_template_kwargs"] = {"enable_thinking": True}

    url = base_url.rstrip("/") + "/chat/completions"
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    t_first: float | None = None
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    usage: dict[str, Any] = {}
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            val = line[5:].strip()
            if not val or val == "[DONE]":
                continue
            evt = json.loads(val)
            if evt.get("usage"):
                usage = evt["usage"]
            ch = evt.get("choices") or []
            if not ch:
                continue
            d = ch[0].get("delta") or {}
            c = d.get("content")
            r = d.get("reasoning_content") or d.get("reasoning")
            if (c or r) and t_first is None:
                t_first = time.perf_counter()
            if c:
                content_parts.append(c)
            if r:
                reasoning_parts.append(r)
    t_end = time.perf_counter()
    if t_first is None:
        t_first = t_end
    ttft_s = t_first - t0
    dec_s = max(t_end - t_first, 1e-6)
    ptok = int(usage.get("prompt_tokens", 0) or 0)
    ctok = int(usage.get("completion_tokens", 0) or 0)
    cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0)
    prefill_tps = ptok / max(ttft_s, 1e-6)
    decode_tps = max(ctok - 1, 1) / dec_s if ctok > 1 else ctok / max(t_end - t0, 1e-6)
    text = "".join(content_parts)
    reasoning = "".join(reasoning_parts)
    return {
        "prompt_tokens": ptok,
        "cached_tokens": cached,
        "completion_tokens": ctok,
        "ttft_s": round(ttft_s, 4),
        "ttft_ms": round(ttft_s * 1000.0, 1),
        "prefill_tok_s": round(prefill_tps, 1),
        "decode_tok_s": round(decode_tps, 1),
        "wall_s": round(t_end - t0, 3),
        "content": text,
        "reasoning_len": len(reasoning),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8091/v1")
    ap.add_argument("--model", default="qwen4-35b-a3b")
    ap.add_argument("--depths", default="4096,8192,16384,32768,65536,131072,262144,500000")
    ap.add_argument("--warm-depths", default="131072")
    ap.add_argument("--low-decode-depths", default="")
    ap.add_argument("--max-tokens", type=int, default=128)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    depths = [int(x) for x in args.depths.split(",") if x.strip()]
    warm_set = {int(x) for x in args.warm_depths.split(",") if x.strip()}
    low_set = {int(x) for x in args.low_decode_depths.split(",") if x.strip()}

    rows: list[dict[str, Any]] = []
    warm_rows: list[dict[str, Any]] = []
    low_rows: list[dict[str, Any]] = []

    run_nonce = str(int(time.time()))
    # Quick 2K BPE calibration so every rung lands cleanly near exact target BPE tokens
    cal_prompt = build_prompt(2048, f"cal-{run_nonce}", "CAL-000", chars_per_tok=4.0)
    cal_r = stream_chat(args.url, args.model, cal_prompt, max_tokens=8, thinking="off")
    cpt = len(cal_prompt) / max(cal_r["prompt_tokens"], 1)
    print(f"Calibrated BPE density: {cpt:.3f} chars/token (probe={cal_r['prompt_tokens']} tok)", flush=True)

    for d in depths:
        needle = f"BLKW-{d}-{hashlib.md5(f'{run_nonce}:{d}'.encode()).hexdigest()[:6].upper()}"
        prompt = build_prompt(d, f"cold-{run_nonce}-{d}", needle, chars_per_tok=cpt)
        print(f"=== Cold Prefill target={d:,} tokens ===", flush=True)
        r = stream_chat(args.url, args.model, prompt, max_tokens=args.max_tokens, thinking="off")
        hit = needle in r["content"]
        row = {
            "target_tokens": d,
            "prompt_tokens": r["prompt_tokens"],
            "cached_tokens": r["cached_tokens"],
            "completion_tokens": r["completion_tokens"],
            "ttft_s": r["ttft_s"],
            "ttft_ms": r["ttft_ms"],
            "prefill_tok_s": r["prefill_tok_s"],
            "decode_tok_s": r["decode_tok_s"],
            "needle_hit": hit,
            "snippet": r["content"][:160],
        }
        rows.append(row)
        print(
            f"  [COLD {d:7,d}] exact_tok={r['prompt_tokens']:7,d} cached={r['cached_tokens']:6,d} | "
            f"prefill={r['prefill_tok_s']:8.1f} tok/s | TTFT={r['ttft_s']:6.3f}s | "
            f"decode={r['decode_tok_s']:6.1f} tok/s | needle={'PASS' if hit else 'FAIL'}",
            flush=True,
        )

        if d in warm_set:
            # Immediate warm follow-up with tiny suffix delta so prefix cache hits ~99.9%
            warm_prompt = prompt + "\nConfirm the exact code once more in one sentence."
            rw = stream_chat(args.url, args.model, warm_prompt, max_tokens=128, thinking="off")
            whit = needle in rw["content"]
            wrow = {
                "target_tokens": d,
                "prompt_tokens": rw["prompt_tokens"],
                "cached_tokens": rw["cached_tokens"],
                "cache_hit_pct": round(100.0 * rw["cached_tokens"] / max(rw["prompt_tokens"], 1), 2),
                "ttft_s": rw["ttft_s"],
                "ttft_ms": rw["ttft_ms"],
                "decode_tok_s": rw["decode_tok_s"],
                "needle_hit": whit,
            }
            warm_rows.append(wrow)
            print(
                f"  [WARM {d:7,d}] exact_tok={rw['prompt_tokens']:7,d} cached={rw['cached_tokens']:7,d} ({wrow['cache_hit_pct']}%) | "
                f"TTFT={rw['ttft_ms']:6.1f} ms | decode={rw['decode_tok_s']:6.1f} tok/s | needle={'PASS' if whit else 'FAIL'}",
                flush=True,
            )

        if d in low_set:
            low_prompt = prompt + "\nNow verify the code and explain why distributed consensus matters."
            rl = stream_chat(args.url, args.model, low_prompt, max_tokens=256, thinking="low")
            lrow = {
                "target_tokens": d,
                "prompt_tokens": rl["prompt_tokens"],
                "cached_tokens": rl["cached_tokens"],
                "completion_tokens": rl["completion_tokens"],
                "ttft_ms": rl["ttft_ms"],
                "decode_tok_s": rl["decode_tok_s"],
                "needle_hit": needle in (rl["content"] + " "),
            }
            low_rows.append(lrow)
            print(
                f"  [LOW  {d:7,d}] exact_tok={rl['prompt_tokens']:7,d} cached={rl['cached_tokens']:7,d} | "
                f"TTFT={rl['ttft_ms']:6.1f} ms | decode={rl['decode_tok_s']:6.1f} tok/s | ctok={rl['completion_tokens']}",
                flush=True,
            )

    payload = {
        "schema": "bonelli-prefill-depth-ladder/1.0",
        "model": args.model,
        "cold_rows": rows,
        "warm_rows": warm_rows,
        "low_depth_decode_rows": low_rows,
        "ruler_pass": sum(1 for r in rows if r["needle_hit"]),
        "ruler_total": len(rows),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Saved -> {out} (RULER {payload['ruler_pass']}/{payload['ruler_total']})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
