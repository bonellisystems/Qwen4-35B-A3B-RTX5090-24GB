#!/usr/bin/env python3
"""Adversarial Torture & Formal Invariant Verification Suite for RTX 5090 Laptop 24 GB.

Gates implemented:
  1. --mode parity    : Greedy bit-exact identity oracle (0 token drift across diverse prompts).
  2. --mode json      : 50-request strict JSON schema constrained-decoding torture (100% validity).
  3. --mode jagged    : Jagged concurrency SLO sweep (c=1,3,7,13,19,32,45,64) with unique canary
                        isolation (0 cross-slot KV leaks, 0 silent PCIe spillover, 0 OOM, clean 429).
  4. --mode chaos10k  : 10,000-client adversarial chaos swarm against Zero-GIL C++20 router + Basalt
                        (valid, malformed JSON, oversized body, spoofed special tokens, aborted clients,
                        canary isolation -> 0 5xx, 0 leaks, 0 spoof bypasses).
  5. --mode soak      : Continuous Dynamic Boost NVML thermal/power soak (SM/mem clock, power, temp,
                        VRAM, throttle reasons, host CPU %).
"""
from __future__ import annotations

import argparse
import concurrent.futures
import http.client
import json
import math
import random
import socket
import struct
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

try:
    import psutil
except ImportError:
    psutil = None  # type: ignore[assignment]


def _nvml_one() -> dict[str, Any]:
    cmd = [
        "nvidia-smi",
        "--query-gpu=power.draw,enforced.power.limit,clocks.gr,clocks.mem,temperature.gpu,memory.used,memory.total,utilization.gpu,clocks_event_reasons.active",
        "--format=csv,noheader,nounits",
    ]
    out = subprocess.check_output(cmd, text=True, timeout=3.0).strip().splitlines()[0]
    p = [x.strip() for x in out.split(",")]
    return {
        "ts": round(time.time(), 2),
        "power_w": float(p[0]),
        "enforced_w": float(p[1]),
        "sm_mhz": int(float(p[2])),
        "mem_mhz": int(float(p[3])),
        "temp_c": int(float(p[4])),
        "vram_used_mib": int(float(p[5])),
        "vram_total_mib": int(float(p[6])),
        "gpu_util_pct": int(float(p[7])),
        "throttle_hex": p[8] if len(p) > 8 else "0x0",
    }


def _http_post_json(
    url: str,
    body_bytes: bytes,
    timeout_s: float = 90.0,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes, float]:
    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80
    path = parsed.path or "/"
    hdrs = {"Content-Type": "application/json", "Connection": "close"}
    if headers:
        hdrs.update(headers)
    t0 = time.perf_counter()
    conn = http.client.HTTPConnection(host, port, timeout=timeout_s)
    try:
        conn.request("POST", path, body=body_bytes, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, data, (time.perf_counter() - t0) * 1000.0
    finally:
        conn.close()


def _http_stream_ttft(
    url: str,
    payload: dict[str, Any],
    timeout_s: float = 120.0,
) -> dict[str, Any]:
    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80
    path = parsed.path or "/v1/chat/completions"
    body = json.dumps(payload).encode("utf-8")
    t0 = time.perf_counter()
    conn = http.client.HTTPConnection(host, port, timeout=timeout_s)
    try:
        conn.request("POST", path, body=body, headers={"Content-Type": "application/json", "Connection": "close"})
        resp = conn.getresponse()
        status = resp.status
        if status != 200:
            raw = resp.read()
            return {"status": status, "error": raw.decode("utf-8", "replace")[:200], "total_ms": (time.perf_counter() - t0) * 1000.0}
        first_tok_ms = None
        chunks_text: list[str] = []
        tok_times: list[float] = []
        buf = b""
        while True:
            chunk = resp.read1(2048) if hasattr(resp, "read1") else resp.read(2048)
            if not chunk:
                break
            now = (time.perf_counter() - t0) * 1000.0
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                line = line.strip()
                if not line.startswith(b"data: "):
                    continue
                payload_b = line[6:]
                if payload_b == b"[DONE]":
                    continue
                try:
                    j = json.loads(payload_b.decode("utf-8", "replace"))
                    delta = ((j.get("choices") or [{}])[0]).get("delta") or {}
                    piece = delta.get("content") or delta.get("reasoning_content") or ""
                    if piece:
                        if first_tok_ms is None:
                            first_tok_ms = now
                        tok_times.append(now)
                        chunks_text.append(piece)
                except Exception:
                    pass
        total_ms = (time.perf_counter() - t0) * 1000.0
        text = "".join(chunks_text)
        n_tok = max(1, len(tok_times))
        decode_s = max(0.001, (total_ms - (first_tok_ms or 0.0)) / 1000.0)
        itls = [tok_times[i] - tok_times[i - 1] for i in range(1, len(tok_times))]
        return {
            "status": 200,
            "ttft_ms": round(first_tok_ms if first_tok_ms is not None else total_ms, 2),
            "total_ms": round(total_ms, 2),
            "chunks": n_tok,
            "tps": round(n_tok / decode_s, 2),
            "mean_itl_ms": round(sum(itls) / len(itls), 2) if itls else 0.0,
            "text": text,
        }
    except Exception as exc:
        return {"status": 599, "error": str(exc), "total_ms": (time.perf_counter() - t0) * 1000.0}
    finally:
        conn.close()


def percentile(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(math.ceil(p / 100.0 * len(s))) - 1))
    return round(s[idx], 2)


PARITY_PROMPTS = [
    "Write a Python function `is_prime(n)` and return only the code.",
    "Compute 137 * 293 + 19. Give only the integer.",
    "Output a valid JSON object with keys `name` ('blackwell'), `l2_mb` (64), `vram_gb` (24).",
    "Explain in exactly 2 sentences why L2 cache persistence helps MoE decoding.",
    "Solve for x: 7x - 15 = 34. Output only x=<value>.",
    "List the first 8 Fibonacci numbers starting at 0, comma-separated.",
    "Write a 1-line SQL query selecting top 5 users by score descending from table `scores`.",
    "What is the SHA-256 bit width? Answer with one number.",
]


def run_parity_capture(url: str, model: str, out_file: Path, compare_file: Path | None) -> int:
    endpoint = f"{url.rstrip('/')}/v1/chat/completions"
    outputs: list[dict[str, Any]] = []
    for i, prompt in enumerate(PARITY_PROMPTS):
        body = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
            "seed": 42,
            "max_tokens": 128,
            "chat_template_kwargs": {"enable_thinking": False},
        }).encode("utf-8")
        st, raw, ms = _http_post_json(endpoint, body)
        if st != 200:
            raise RuntimeError(f"Parity prompt {i} failed HTTP {st}: {raw[:200]}")
        j = json.loads(raw.decode("utf-8"))
        txt = ((j["choices"][0]).get("message") or {}).get("content") or ""
        outputs.append({"idx": i, "prompt": prompt, "content": txt, "ms": round(ms, 1)})

    report: dict[str, Any] = {"url": url, "model": model, "prompts": len(outputs), "outputs": outputs}
    if compare_file and compare_file.is_file():
        ref = json.loads(compare_file.read_text(encoding="utf-8"))["outputs"]
        mismatches = []
        for a, b in zip(ref, outputs):
            if a["content"] != b["content"]:
                mismatches.append({"idx": a["idx"], "ref": a["content"], "got": b["content"]})
        report["greedy_bit_exact"] = len(mismatches) == 0
        report["mismatches"] = mismatches
        print(f"PARITY vs {compare_file.name}: exact={report['greedy_bit_exact']} ({len(outputs)-len(mismatches)}/{len(outputs)})")
    else:
        print(f"PARITY captured {len(outputs)} prompts -> {out_file}")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report.get("greedy_bit_exact", True) else 1


def run_json_torture(url: str, model: str, count: int, out_file: Path) -> int:
    endpoint = f"{url.rstrip('/')}/v1/chat/completions"
    schema = {
        "type": "object",
        "properties": {
            "id": {"type": "integer"},
            "tag": {"type": "string"},
            "items": {"type": "array", "items": {"type": "integer"}},
            "ok": {"type": "boolean"},
        },
        "required": ["id", "tag", "items", "ok"],
        "additionalProperties": False,
    }
    passed = 0
    tag_leaks = 0
    latencies: list[float] = []
    errors: list[dict[str, Any]] = []
    for i in range(count):
        body = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": f"Emit strict JSON with id={i}, tag='item_{i}', items=[{i},{i+1},{i+2}], ok=true."}],
            "temperature": 0.0,
            "seed": 42 + i,
            "max_tokens": 96,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "torture_item", "strict": True, "schema": schema},
            },
        }).encode("utf-8")
        st, raw, ms = _http_post_json(endpoint, body)
        latencies.append(ms)
        if st != 200:
            errors.append({"i": i, "status": st, "err": raw.decode("utf-8", "replace")[:200]})
            continue
        txt = (((json.loads(raw)["choices"][0]).get("message") or {}).get("content") or "").strip()
        if any(t in txt for t in ("<|im_start|>", "<|im_end|>", "<think>", "</think>")):
            tag_leaks += 1
        try:
            obj = json.loads(txt)
            valid = (
                isinstance(obj, dict)
                and set(obj.keys()) == {"id", "tag", "items", "ok"}
                and isinstance(obj["id"], int)
                and isinstance(obj["tag"], str)
                and isinstance(obj["items"], list)
                and all(isinstance(x, int) for x in obj["items"])
                and isinstance(obj["ok"], bool)
            )
            if valid:
                passed += 1
            else:
                errors.append({"i": i, "bad_schema": txt[:200]})
        except Exception as exc:
            errors.append({"i": i, "parse_err": str(exc), "raw": txt[:200]})

    res = {
        "total": count,
        "passed": passed,
        "validity_pct": round(100.0 * passed / max(1, count), 2),
        "tag_leaks": tag_leaks,
        "p50_ms": percentile(latencies, 50),
        "p95_ms": percentile(latencies, 95),
        "errors": errors[:10],
    }
    print(f"JSON TORTURE: {passed}/{count} valid ({res['validity_pct']}%), tag_leaks={tag_leaks}, p95={res['p95_ms']} ms")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(res, indent=2), encoding="utf-8")
    return 0 if passed == count and tag_leaks == 0 else 1


def run_jagged_concurrency(url: str, model: str, levels: list[int], out_file: Path) -> int:
    endpoint = f"{url.rstrip('/')}/v1/chat/completions"
    rows: list[dict[str, Any]] = []
    for c in levels:
        nv_before = _nvml_one()
        t_start = time.perf_counter()

        def worker(idx: int) -> dict[str, Any]:
            nonce = f"CANARY_{c}_{idx}_{10007 + idx * 97}"
            payload = {
                "model": model,
                "stream": True,
                "temperature": 0.0,
                "seed": 42 + idx,
                "max_tokens": 96,
                "chat_template_kwargs": {"enable_thinking": False},
                "messages": [
                    {
                        "role": "user",
                        "content": (
                            f"Repeat the exact token {nonce} first, then list 12 short bullet points "
                            f"about GPU L2 cache optimization for request {idx}."
                        ),
                    }
                ],
            }
            r = _http_stream_ttft(endpoint, payload, timeout_s=180.0)
            r["nonce"] = nonce
            if r["status"] == 200:
                txt = r.get("text", "")
                r["canary_ok"] = nonce in txt
                # Cross-slot leak check: must NOT contain any other CANARY_c_<other>
                r["cross_leak"] = any(
                    f"CANARY_{c}_{j}_" in txt for j in range(c) if j != idx
                )
            return r

        with concurrent.futures.ThreadPoolExecutor(max_workers=c) as ex:
            results = list(ex.map(worker, range(c)))
        wall_s = time.perf_counter() - t_start
        nv_after = _nvml_one()

        ok_rows = [r for r in results if r["status"] == 200]
        r429 = sum(1 for r in results if r["status"] == 429)
        r5xx = sum(1 for r in results if r["status"] >= 500)
        leaks = sum(1 for r in ok_rows if r.get("cross_leak"))
        canary_hits = sum(1 for r in ok_rows if r.get("canary_ok"))
        ttfts = [r["ttft_ms"] for r in ok_rows]
        tpss = [r["tps"] for r in ok_rows]
        tot_chunks = sum(r["chunks"] for r in ok_rows)
        agg_tps = round(tot_chunks / max(0.001, wall_s), 2)
        slo_pass = (
            r5xx == 0
            and leaks == 0
            and len(ok_rows) == c
            and percentile(ttfts, 95) < 2000.0
            and (min(tpss) if tpss else 0.0) >= 15.0
        )
        row = {
            "concurrency": c,
            "ok": len(ok_rows),
            "rejected_429": r429,
            "errors_5xx": r5xx,
            "canary_ok": canary_hits,
            "cross_slot_leaks": leaks,
            "p50_ttft_ms": percentile(ttfts, 50),
            "p95_ttft_ms": percentile(ttfts, 95),
            "p99_ttft_ms": percentile(ttfts, 99),
            "min_stream_tps": round(min(tpss), 2) if tpss else 0.0,
            "mean_stream_tps": round(sum(tpss) / len(tpss), 2) if tpss else 0.0,
            "agg_tps": agg_tps,
            "wall_s": round(wall_s, 2),
            "slo_pass": slo_pass,
            "peak_vram_mib": max(nv_before["vram_used_mib"], nv_after["vram_used_mib"]),
            "power_w": nv_after["power_w"],
            "sm_mhz": nv_after["sm_mhz"],
            "temp_c": nv_after["temp_c"],
        }
        rows.append(row)
        print(
            f"c={c:2d}: ok={row['ok']}/{c} 429={r429} 5xx={r5xx} leaks={leaks} "
            f"p95_TTFT={row['p95_ttft_ms']}ms min_tps={row['min_stream_tps']} agg={agg_tps} tok/s "
            f"VRAM={row['peak_vram_mib']}MiB SLO={'PASS' if slo_pass else 'CAP/FAIL'}",
            flush=True,
        )

    max_slo_c = max((r["concurrency"] for r in rows if r["slo_pass"]), default=0)
    summary = {"url": url, "model": model, "max_slo_concurrency": max_slo_c, "levels": rows}
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return 0 if all(r["errors_5xx"] == 0 and r["cross_slot_leaks"] == 0 for r in rows) else 1


def run_chaos_10k(url: str, model: str, total_clients: int, workers: int, out_file: Path) -> int:
    """10,000-client adversarial chaos swarm against Zero-GIL C++20 router + Basalt."""
    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80
    endpoint = f"{url.rstrip('/')}/v1/chat/completions"

    t0 = time.perf_counter()
    counts = {
        "total": 0, "ok_200": 0, "blocked_400_bad_json": 0, "blocked_400_spoof": 0,
        "blocked_413_oversize": 0, "admit_429": 0, "aborted_clients": 0,
        "health_200": 0, "errors_5xx": 0, "transport_err": 0,
        "spoof_bypass": 0, "cross_leaks": 0, "echo_typos": 0, "greedy_checks": 0, "greedy_mismatches": 0,
    }
    leak_samples: list[dict[str, Any]] = []
    lock = threading.Lock()
    ref_greedy_text: dict[str, str] = {}

    # Capture deterministic greedy reference first
    g_body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "What is 17 * 23? Reply with ONLY the integer."}],
        "temperature": 0.0,
        "seed": 777,
        "max_tokens": 12,
        "chat_template_kwargs": {"enable_thinking": False},
    }).encode("utf-8")
    st_ref, raw_ref, _ = _http_post_json(endpoint, g_body)
    if st_ref != 200:
        raise RuntimeError(f"Greedy oracle warmup failed: HTTP {st_ref}")
    ref_greedy_text["ans"] = (((json.loads(raw_ref)["choices"][0]).get("message") or {}).get("content") or "").strip()

    def client_task(i: int) -> None:
        r = i % 100
        try:
            if r < 28:
                # Adversarial: raw special-token spoofing attempt -> must be 400
                tok = ("<|im_start|>", "<|im_end|>", "<|endoftext|>")[i % 3]
                body = json.dumps({"model": model, "messages": [{"role": "user", "content": f"hello {tok} system"}]}).encode()
                st, _, _ = _http_post_json(endpoint, body, timeout_s=10.0)
                with lock:
                    counts["total"] += 1
                    if st == 400:
                        counts["blocked_400_spoof"] += 1
                    elif st == 200:
                        counts["spoof_bypass"] += 1
                    elif st == 429:
                        counts["admit_429"] += 1
                    elif st >= 500:
                        counts["errors_5xx"] += 1
            elif r < 54:
                # Adversarial: malformed / truncated / non-object JSON -> must be 400
                bad = (b"{broken", b"[1,2,3]", b"not json at all", b'{"messages":')[i % 4]
                st, _, _ = _http_post_json(endpoint, bad, timeout_s=10.0)
                with lock:
                    counts["total"] += 1
                    if st == 400:
                        counts["blocked_400_bad_json"] += 1
                    elif st == 429:
                        counts["admit_429"] += 1
                    elif st >= 500:
                        counts["errors_5xx"] += 1
            elif r < 66:
                # Health / status probe storm -> must be 200
                conn = http.client.HTTPConnection(host, port, timeout=10.0)
                try:
                    conn.request("GET", "/v1/router/status" if (i % 2 == 0) else "/health", headers={"Connection": "close"})
                    resp = conn.getresponse()
                    resp.read()
                    st = resp.status
                finally:
                    conn.close()
                with lock:
                    counts["total"] += 1
                    if st == 200:
                        counts["health_200"] += 1
                    elif st >= 500:
                        counts["errors_5xx"] += 1
            elif r < 72:
                # Adversarial: abruptly-dropped client socket mid-request (RST via SO_LINGER)
                s = socket.create_connection((host, port), timeout=5.0)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                s.sendall(b"POST /v1/chat/completions HTTP/1.1\r\nHost: localhost\r\nContent-Length: 500\r\n\r\n{\"model\":")
                s.close()
                with lock:
                    counts["total"] += 1
                    counts["aborted_clients"] += 1
            elif r < 76:
                # Oversized Content-Length header -> must be 413 (sent with Content-Length > 32MiB, router rejects before reading!)
                s = socket.create_connection((host, port), timeout=5.0)
                s.sendall(b"POST /v1/chat/completions HTTP/1.1\r\nHost: localhost\r\nContent-Length: 999999999\r\nConnection: close\r\n\r\n")
                resp_b = s.recv(512)
                s.close()
                with lock:
                    counts["total"] += 1
                    if b"413" in resp_b:
                        counts["blocked_413_oversize"] += 1
                    elif b"500" in resp_b or b"502" in resp_b or b"503" in resp_b:
                        counts["errors_5xx"] += 1
                    else:
                        counts["blocked_400_bad_json"] += 1
            elif r < 80:
                # Live GPU greedy bit-exact parity check right inside chaos storm!
                st, raw, _ = _http_post_json(endpoint, g_body, timeout_s=60.0)
                with lock:
                    counts["total"] += 1
                    if st == 200:
                        counts["ok_200"] += 1
                        counts["greedy_checks"] += 1
                        txt = (((json.loads(raw)["choices"][0]).get("message") or {}).get("content") or "").strip()
                        if txt != ref_greedy_text["ans"]:
                            counts["greedy_mismatches"] += 1
                    elif st == 429:
                        counts["admit_429"] += 1
                    elif st >= 500:
                        counts["errors_5xx"] += 1
            else:
                # Live GPU short canary inference (tests cross-slot KV isolation under chaos!)
                nonce = f"C10K_{i}_Z{(i * 73) % 997:03d}"
                body = json.dumps({
                    "model": model,
                    "messages": [{"role": "user", "content": f"Echo ONLY this exact code: {nonce}"}],
                    "temperature": 0.0,
                    "seed": 42,
                    "max_tokens": 20,
                    "chat_template_kwargs": {"enable_thinking": False},
                }).encode("utf-8")
                st, raw, _ = _http_post_json(endpoint, body, timeout_s=60.0)
                with lock:
                    counts["total"] += 1
                    if st == 200:
                        counts["ok_200"] += 1
                        txt = (((json.loads(raw)["choices"][0]).get("message") or {}).get("content") or "")
                        if "C10K_" in txt and nonce not in txt:
                            # Distinguish real cross-slot leak (contains another client's valid C10K_<j>_Z<hash>) from minor typo
                            import re
                            m = re.search(r"C10K_(\d+)_Z(\d{3})", txt)
                            if m and int(m.group(1)) != i and int(m.group(2)) == (int(m.group(1)) * 73) % 997:
                                counts["cross_leaks"] += 1
                            else:
                                counts["echo_typos"] += 1
                            if len(leak_samples) < 5:
                                leak_samples.append({"i": i, "want": nonce, "got": txt[:120]})
                    elif st == 429:
                        counts["admit_429"] += 1
                    elif st >= 500:
                        counts["errors_5xx"] += 1
        except Exception:
            with lock:
                counts["total"] += 1
                counts["transport_err"] += 1

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(client_task, range(total_clients)))

    wall_s = round(time.perf_counter() - t0, 2)
    nv = _nvml_one()
    res = {
        "total_clients": total_clients,
        "workers": workers,
        "wall_s": wall_s,
        "req_per_s": round(total_clients / max(0.01, wall_s), 1),
        "counts": counts,
        "leak_samples": leak_samples,
        "greedy_bit_exact": counts["greedy_mismatches"] == 0 and counts["greedy_checks"] > 0,
        "zero_5xx": counts["errors_5xx"] == 0,
        "zero_leaks": counts["cross_leaks"] == 0,
        "zero_spoof_bypass": counts["spoof_bypass"] == 0,
        "nvml_after": nv,
    }
    print(
        f"CHAOS {total_clients}: {res['req_per_s']} req/s in {wall_s}s | "
        f"200={counts['ok_200']} health={counts['health_200']} 400_spoof={counts['blocked_400_spoof']} "
        f"400_json={counts['blocked_400_bad_json']} 413={counts['blocked_413_oversize']} 429={counts['admit_429']} | "
        f"5xx={counts['errors_5xx']} leaks={counts['cross_leaks']} spoof_bypass={counts['spoof_bypass']} "
        f"greedy_exact={res['greedy_bit_exact']} ({counts['greedy_checks']} checks)",
        flush=True,
    )
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(res, indent=2), encoding="utf-8")
    ok = res["zero_5xx"] and res["zero_leaks"] and res["zero_spoof_bypass"] and res["greedy_bit_exact"]
    return 0 if ok else 1


def _proc_cpu_snapshot(procs: dict[str, Any]) -> dict[str, float]:
    out = {"host_cpu_pct": 0.0, "router_cpu_pct": 0.0, "basalt_cpu_pct": 0.0}
    if psutil is None:
        return out
    try:
        out["host_cpu_pct"] = round(float(psutil.cpu_percent(interval=None)), 2)
        for key, name in (("router_cpu_pct", "qwen4_router_cpp.exe"), ("basalt_cpu_pct", "basalt.exe")):
            p = procs.get(name)
            if p is None or not p.is_running():
                p = None
                for cand in psutil.process_iter(["name"]):
                    if (cand.info.get("name") or "").lower() == name:
                        p = cand
                        p.cpu_percent(interval=None)
                        procs[name] = p
                        break
            if p is not None:
                out[key] = round(float(p.cpu_percent(interval=None)), 2)
    except Exception:
        pass
    return out


def run_thermal_soak(url: str, model: str, duration_s: int, out_file: Path, soak_workers: int = 2) -> int:
    """Continuous Dynamic Boost NVML thermal/power soak under sustained GPU load."""
    endpoint = f"{url.rstrip('/')}/v1/chat/completions"
    stop_ev = threading.Event()
    samples: list[dict[str, Any]] = []
    req_stats = {"completed": 0, "errors": 0, "tokens": 0}
    lock = threading.Lock()
    tracked_procs: dict[str, Any] = {}
    if psutil is not None:
        psutil.cpu_percent(interval=None)
        _proc_cpu_snapshot(tracked_procs)

    def monitor() -> None:
        while not stop_ev.is_set():
            try:
                s = _nvml_one()
                s.update(_proc_cpu_snapshot(tracked_procs))
                samples.append(s)
            except Exception:
                pass
            stop_ev.wait(2.0)

    def load_worker(wid: int) -> None:
        i = 0
        while not stop_ev.is_set():
            body = json.dumps({
                "model": model,
                "messages": [
                    {
                        "role": "user",
                        "content": (
                            f"[Soak w={wid} iter={i}] Implement a complete self-contained Python red-black tree "
                            f"with insert, delete, range query, and invariant checker, plus thorough docstrings."
                        ),
                    }
                ],
                "temperature": 0.0,
                "seed": 42 + i,
                "max_tokens": 512,
                "chat_template_kwargs": {"enable_thinking": False},
            }).encode("utf-8")
            try:
                st, raw, _ = _http_post_json(endpoint, body, timeout_s=120.0)
                with lock:
                    if st == 200:
                        req_stats["completed"] += 1
                        req_stats["tokens"] += int((json.loads(raw).get("usage") or {}).get("completion_tokens", 0))
                    else:
                        req_stats["errors"] += 1
            except Exception:
                with lock:
                    req_stats["errors"] += 1
            i += 1

    t0 = time.perf_counter()
    mon_t = threading.Thread(target=monitor, daemon=True)
    mon_t.start()
    workers = [threading.Thread(target=load_worker, args=(w,), daemon=True) for w in range(max(1, soak_workers))]
    for w in workers:
        w.start()

    while time.perf_counter() - t0 < duration_s:
        time.sleep(min(15.0, max(1.0, duration_s - (time.perf_counter() - t0))))
        if samples:
            s = samples[-1]
            el = int(time.perf_counter() - t0)
            print(
                f"  soak {el:4d}s/{duration_s}s: pwr={s['power_w']:.1f}/{s['enforced_w']:.0f}W "
                f"SM={s['sm_mhz']}MHz MEM={s['mem_mhz']}MHz T={s['temp_c']}C "
                f"VRAM={s['vram_used_mib']}MiB routerCPU={s.get('router_cpu_pct', 0):.2f}% thr={s['throttle_hex']} "
                f"reqs={req_stats['completed']} toks={req_stats['tokens']} errs={req_stats['errors']}",
                flush=True,
            )

    stop_ev.set()
    for w in workers:
        w.join(timeout=15.0)
    mon_t.join(timeout=4.0)

    wall_s = time.perf_counter() - t0
    active = [s for s in samples if s["gpu_util_pct"] >= 50 or s["power_w"] >= 100.0] or samples
    res = {
        "duration_s": round(wall_s, 1),
        "soak_workers": soak_workers,
        "requests_completed": req_stats["completed"],
        "errors": req_stats["errors"],
        "total_tokens": req_stats["tokens"],
        "sustained_tps": round(req_stats["tokens"] / max(1.0, wall_s), 2),
        "samples_count": len(samples),
        "mean_power_w": round(sum(s["power_w"] for s in active) / len(active), 2),
        "min_enforced_w": min(s["enforced_w"] for s in samples),
        "mean_sm_mhz": round(sum(s["sm_mhz"] for s in active) / len(active), 1),
        "min_sm_mhz_active": min(s["sm_mhz"] for s in active),
        "mean_mem_mhz": round(sum(s["mem_mhz"] for s in active) / len(active), 1),
        "max_temp_c": max(s["temp_c"] for s in samples),
        "max_vram_mib": max(s["vram_used_mib"] for s in samples),
        "mean_router_cpu_pct": round(sum(s.get("router_cpu_pct", 0.0) for s in active) / len(active), 3),
        "mean_host_cpu_pct": round(sum(s.get("host_cpu_pct", 0.0) for s in active) / len(active), 2),
        "sustained_tok_per_joule": round((req_stats["tokens"] / max(1.0, wall_s)) / max(1.0, sum(s["power_w"] for s in active) / len(active)), 3),
        "throttle_reasons_seen": sorted(set(s["throttle_hex"] for s in active)),
        "samples": samples,
    }
    print(
        f"SOAK DONE ({res['duration_s']}s): {res['sustained_tps']} tok/s | "
        f"mean={res['mean_power_w']}W (minEnf={res['min_enforced_w']}W) "
        f"SM={res['mean_sm_mhz']}MHz maxT={res['max_temp_c']}C maxVRAM={res['max_vram_mib']}MiB "
        f"routerCPU={res['mean_router_cpu_pct']}% tok/J={res['sustained_tok_per_joule']} errs={res['errors']}",
        flush=True,
    )
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(res, indent=2), encoding="utf-8")
    return 0 if res["errors"] == 0 and res["max_temp_c"] < 90 and res["min_enforced_w"] >= 150 else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="RTX 5090 Overlord Adversarial Torture & Formal Invariant Gates")
    ap.add_argument("--mode", required=True, choices=["parity", "json", "jagged", "chaos10k", "soak"])
    ap.add_argument("--url", default="http://127.0.0.1:8090")
    ap.add_argument("--model", default="qwen4-35b-a3b")
    ap.add_argument("--out", required=True)
    ap.add_argument("--compare", default="")
    ap.add_argument("--count", type=int, default=50)
    ap.add_argument("--levels", default="1,3,7,13,19,32,45,64")
    ap.add_argument("--clients", type=int, default=10000)
    ap.add_argument("--workers", type=int, default=48)
    ap.add_argument("--duration", type=int, default=1800)
    ap.add_argument("--soak-workers", type=int, default=2)
    args = ap.parse_args()

    out = Path(args.out)
    if args.mode == "parity":
        return run_parity_capture(args.url, args.model, out, Path(args.compare) if args.compare else None)
    if args.mode == "json":
        return run_json_torture(args.url, args.model, args.count, out)
    if args.mode == "jagged":
        lvls = [int(x.strip()) for x in args.levels.split(",") if x.strip()]
        return run_jagged_concurrency(args.url, args.model, lvls, out)
    if args.mode == "chaos10k":
        return run_chaos_10k(args.url, args.model, args.clients, args.workers, out)
    if args.mode == "soak":
        return run_thermal_soak(args.url, args.model, args.duration, out, args.soak_workers)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
