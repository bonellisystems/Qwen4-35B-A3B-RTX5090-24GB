#!/usr/bin/env python3
"""Canonical Concurrency & Goodput SLO Ladder with p50/p95 TTFT and p95 ITL (ms).

Measures C=1,2,4,8,12,15,16,18,32,48,64 across Thinking OFF and Effort low,
capturing exact usage.completion_tokens, aggregate & per-stream tok/s,
p50/p95 TTFT, p95 ITL (inter-token latency), and clean 429 admission cap counts.
"""
from __future__ import annotations

import argparse
import json
import math
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any


def percentile(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def one_stream(url: str, model: str, idx: int, max_tok: int, thinking: str) -> dict[str, Any]:
    prompt = (
        f"Write a clean, well-structured Python class implementing an AVL balanced binary search tree "
        f"with insert and search (variant #{idx}). Return only Python code."
    )
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tok,
        "temperature": 0.0 if thinking == "off" else 1.0,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if thinking == "off":
        payload["reasoning_effort"] = "none"
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    else:
        payload["reasoning_effort"] = thinking
        payload["chat_template_kwargs"] = {"enable_thinking": True}

    endpoint = url.rstrip("/") + "/v1/chat/completions"
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    ttft = None
    last_tok_t = None
    itls_ms: list[float] = []
    toks = 0
    finish_reason = ""
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if not data or data == "[DONE]":
                    continue
                obj = json.loads(data)
                if obj.get("usage") and obj["usage"].get("completion_tokens"):
                    toks = int(obj["usage"]["completion_tokens"])
                ch = obj.get("choices") or []
                if ch:
                    delta = ch[0].get("delta") or {}
                    if delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning"):
                        now = time.perf_counter()
                        if ttft is None:
                            ttft = now - t0
                        elif last_tok_t is not None:
                            itls_ms.append((now - last_tok_t) * 1000.0)
                        last_tok_t = now
                    if ch[0].get("finish_reason"):
                        finish_reason = str(ch[0]["finish_reason"])
        dt = time.perf_counter() - t0
        # Mean per-token ITL = decode_ms / max(toks - 1, 1) (more accurate with speculative multi-token chunks)
        dec_ms = max(dt - (ttft if ttft is not None else dt), 1e-6) * 1000.0
        mean_itl = dec_ms / max(toks - 1, 1) if toks > 1 else dec_ms
        return {
            "ok": toks > 0,
            "http": 200,
            "toks": toks,
            "ttft": ttft if ttft is not None else dt,
            "dt": dt,
            "mean_itl_ms": mean_itl,
            "chunk_p95_itl_ms": percentile(itls_ms, 95) if itls_ms else mean_itl,
            "finish_reason": finish_reason,
        }
    except urllib.error.HTTPError as e:
        return {"ok": False, "http": e.code, "toks": 0, "ttft": 999.0, "dt": time.perf_counter() - t0, "mean_itl_ms": 0.0, "chunk_p95_itl_ms": 0.0}
    except Exception as e:
        return {"ok": False, "http": 0, "toks": 0, "ttft": 999.0, "dt": time.perf_counter() - t0, "mean_itl_ms": 0.0, "chunk_p95_itl_ms": 0.0, "err": str(e)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8090")
    ap.add_argument("--model", default="qwen4-35b-a3b")
    ap.add_argument("--thinking", default="off", choices=["off", "low"])
    ap.add_argument("--levels", default="1,2,4,8,12,15,16,18,32,48,64")
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    levels = [int(x) for x in args.levels.split(",") if x.strip()]
    rows: list[dict[str, Any]] = []
    for c in levels:
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=c) as ex:
            res = list(ex.map(lambda i: one_stream(args.url, args.model, i, args.max_tokens, args.thinking), range(c)))
        wall = time.perf_counter() - t0
        ok_res = [r for r in res if r["ok"]]
        rej_429 = sum(1 for r in res if r["http"] == 429)
        err_5xx = sum(1 for r in res if not r["ok"] and r["http"] != 429)
        tot_tok = sum(r["toks"] for r in ok_res)
        agg = tot_tok / max(wall, 1e-6)
        per_str = agg / max(len(ok_res), 1) if ok_res else 0.0
        ttfts = [r["ttft"] for r in ok_res]
        itls = [r["mean_itl_ms"] for r in ok_res]
        p50 = percentile(ttfts, 50)
        p95 = percentile(ttfts, 95)
        p95_itl = percentile(itls, 95)
        slo_ok = (len(ok_res) == c) and (p95 < 2.0) and (per_str >= 15.0)
        row = {
            "concurrency": c,
            "ok": len(ok_res),
            "rejected_429": rej_429,
            "errors_other": err_5xx,
            "total_tokens": tot_tok,
            "wall_s": round(wall, 2),
            "agg_tok_s": round(agg, 1),
            "per_stream_wall_tok_s": round(per_str, 2),
            "p50_ttft_s": round(p50, 3),
            "p95_ttft_s": round(p95, 3),
            "p95_itl_ms": round(p95_itl, 2),
            "slo_pass": slo_ok,
        }
        rows.append(row)
        print(
            f"[{args.thinking:3s}] c={c:2d} | ok={len(ok_res):2d}/{c:2d} 429={rej_429:2d} err={err_5xx} | "
            f"agg={agg:7.1f} tok/s | per={per_str:6.2f}/u | p50={p50:5.2f}s p95={p95:5.2f}s | "
            f"p95_itl={p95_itl:5.2f}ms | {'PASS' if slo_ok else 'CLIFF/CAP'}",
            flush=True,
        )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"thinking": args.thinking, "rows": rows}, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
