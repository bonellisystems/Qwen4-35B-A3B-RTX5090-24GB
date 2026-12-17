#!/usr/bin/env python3
"""qwen4_router.py — Prefix-Aware Gateway + Opt-In Recurrent Verification Looping (d=2) for RTX 5090 Basalt.

Features:
  - Zero-overhead d=1 passthrough (streaming SSE + non-streaming, vision, tools, reasoning,
    plus Anthropic /v1/messages passthrough) for model `qwen4-35b-a3b`.
  - Opt-in recurrent verification & refinement loop (d=2) via:
      * model name ending in `-loop` (e.g. `qwen4-35b-a3b-loop`), OR
      * JSON body `"loop_depth": 2`, OR
      * HTTP header `X-Qwen4-Loop-Depth: 2`.
    Runs Pass 1 at full DFlash2 speed (~403-451 tok/s on RTX 5090 @ 175 W), short-circuits
    cleanly on tool calls, multimodal vision, or >24K-char needles (already 100%), then runs
    a KV-cache-hot Pass 2 invariant-verification pass on the same Basalt checkpoint pool
    (zero prompt re-prefill, live token-by-token SSE when stream=true).
  - Hot-reloadable Nighttime Dreaming Tier 1/2 state (`POST /v1/dream/reload`) and opt-in
    local trace logging (`~/.qwen4/state/traces`) for episodic consolidation & KV pre-warming.
  - Pure Python 3.12 standard library (zero extra dependencies, native Windows 11 & Linux).
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from best_of_n import run_best_of_n_tournament
from context_compaction import StickySimCompactor

BASE_MODEL_NAME = os.environ.get("QWEN4_MODEL_ALIAS", "qwen4-35b-a3b")
LOOP_MODEL_NAME = f"{BASE_MODEL_NAME}-loop"
BEST4_MODEL_NAME = f"{BASE_MODEL_NAME}-best4"
R5_MODEL_NAME = f"{BASE_MODEL_NAME}-r5"
BACKEND_MODEL_NAME = os.environ.get("QWEN4_BACKEND_MODEL", "qwen4-35b-a3b")

SPOOF_TOKENS = ("<|im_start|>", "<|im_end|>", "<|endoftext|>", "<|tool_call|>", "<|/tool_call|>")


def sanitize_special_tokens(payload: dict[str, Any]) -> int:
    """Strip forged chat-template control tokens from untrusted user/tool content."""
    stripped = 0
    msgs = payload.get("messages")
    if not isinstance(msgs, list):
        return 0
    for m in msgs:
        if not isinstance(m, dict) or m.get("role") == "system":
            continue
        c = m.get("content")
        if isinstance(c, str):
            new_c = c
            for tok in SPOOF_TOKENS:
                if tok in new_c:
                    stripped += new_c.count(tok)
                    new_c = new_c.replace(tok, "")
            m["content"] = new_c
        elif isinstance(c, list):
            for p in c:
                if isinstance(p, dict) and isinstance(p.get("text"), str):
                    new_t = p["text"]
                    for tok in SPOOF_TOKENS:
                        if tok in new_t:
                            stripped += new_t.count(tok)
                            new_t = new_t.replace(tok, "")
                    p["text"] = new_t
    return stripped


def tournament_mode(payload: dict[str, Any]) -> tuple[int, bool]:
    """Return (n_candidates, refine_top) when -best4 or -r5 is requested, else (0, False)."""
    model = str(payload.get("model", ""))
    if model.endswith("-r5") or model == R5_MODEL_NAME:
        return 4, True
    if model.endswith("-best4") or model == BEST4_MODEL_NAME:
        return 4, False
    return 0, False

LOOP_VERIFY_SYSTEM = (
    "You are running Pass 2 (Recurrent Self-Verification) of a two-pass inference loop. "
    "Carefully verify the Pass 1 draft against EVERY explicit and implicit requirement in the user's prompt:\n"
    "1. For code: mentally execute tricky edge cases (nested quotes/strings, escapes, empty inputs, "
    "boundary indices, KeyError/IndexError, exact function signature and return types).\n"
    "2. For strict formatting / instruction following: count sentences, lines, bullets, columns, "
    "check acrostic initials character-by-character, verify exact numeric sort order (ascending vs descending), "
    "and ensure no extra markdown fences or chatter if raw output was requested.\n"
    "3. For math/logic/MCQ: re-verify arithmetic, recurrence/formula steps, units, and exact requested final answer format.\n"
    "4. Output ONLY the final verified answer that directly answers the original user prompt — "
    "do NOT mention Pass 1, Pass 2, verification, or commentary."
)


def default_state_dir() -> Path:
    return Path.home() / ".qwen4" / "state"


def extract_prefix_key(payload: dict[str, Any]) -> str:
    """Compute a stable KV-prefix affinity key from system message + first user turn."""
    msgs = payload.get("messages")
    if not isinstance(msgs, list) or not msgs:
        return str(payload.get("prompt", ""))[:512]
    parts: list[str] = []
    for m in msgs[:2]:
        role = str(m.get("role", ""))
        content = m.get("content", "")
        if isinstance(content, list):
            txt = " ".join(
                str(p.get("text", ""))
                for p in content
                if isinstance(p, dict) and p.get("type") == "text"
            )
        else:
            txt = str(content)
        parts.append(f"{role}:{txt[:512]}")
    return "|".join(parts)


def is_loop_requested(payload: dict[str, Any], headers: Any) -> int:
    """Return effective loop depth (1 = zero-overhead fast path, 2 = opt-in verification loop)."""
    model = str(payload.get("model", ""))
    hdr_val = None
    if headers is not None:
        hdr_val = headers.get("X-Qwen4-Loop-Depth") or headers.get("x-qwen4-loop-depth")
    raw = payload.get("loop_depth", hdr_val)
    if raw is not None:
        try:
            d = int(raw)
            return max(1, min(d, 3))
        except (TypeError, ValueError):
            pass
    if model.endswith("-loop") or model == LOOP_MODEL_NAME:
        return 2
    return 1


def has_multimodal_content(payload: dict[str, Any]) -> bool:
    for m in payload.get("messages") or []:
        c = m.get("content")
        if isinstance(c, list):
            for part in c:
                if isinstance(part, dict) and part.get("type") in ("image_url", "video_url", "input_audio"):
                    return True
    return False


def estimate_prompt_chars(payload: dict[str, Any]) -> int:
    total = 0
    for m in payload.get("messages") or []:
        c = m.get("content")
        if isinstance(c, str):
            total += len(c)
        elif isinstance(c, list):
            for p in c:
                if isinstance(p, dict) and isinstance(p.get("text"), str):
                    total += len(p["text"])
    return total


def _read_stream_chunk(upstream: http.client.HTTPResponse, size: int = 4096) -> bytes:
    """Read available bytes immediately without blocking to fill buffer (low-TTFT SSE)."""
    if hasattr(upstream, "read1"):
        return upstream.read1(size)
    return upstream.read(size)


class BackendState:
    def __init__(self, url: str, name: str):
        self.url = url.rstrip("/")
        self.name = name
        self.parsed = urllib.parse.urlparse(self.url)
        self.inflight = 0
        self.total_requests = 0
        self.total_errors = 0
        self.healthy = True
        self.last_check = 0.0
        self.avg_latency_ms = 0.0


class Qwen4Router:
    """Prefix-aware Basalt router with least-inflight failover, d=2 looping, and Dreaming hot-reload."""

    def __init__(
        self,
        backends: list[str],
        trace_dir: Path | None = None,
        dream_state_dir: Path | None = None,
    ):
        self.backends = [BackendState(u, f"basalt{i+1}") for i, u in enumerate(backends)]
        self.lock = threading.Lock()
        self.trace_dir = trace_dir
        self.dream_state_dir = dream_state_dir
        self.dream_hints: dict[str, Any] = {}
        self.prefix_pins: dict[str, int] = {}
        self.sim_compactor = StickySimCompactor(
            high_watermark_tokens=int(os.environ.get("QWEN4_SIM_HIGH_TOK", "120000")),
            low_watermark_tokens=int(os.environ.get("QWEN4_SIM_LOW_TOK", "64000")),
        )
        self.stats = {
            "d1_requests": 0,
            "d2_loop_requests": 0,
            "d2_revisions": 0,
            "d2_short_circuits": 0,
            "tournament_requests": 0,
            "sim_compactions": 0,
            "spoof_tokens_stripped": 0,
            "anthropic_requests": 0,
            "dream_reloads": 0,
            "started_at": time.time(),
        }
        if self.trace_dir:
            self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.reload_dream_state()

    def reload_dream_state(self) -> dict[str, Any]:
        """Hot-reload Tier 1/2 Nighttime Dreaming consolidation artifacts with 0.0s downtime."""
        loaded: dict[str, Any] = {"reloaded": False}
        if not self.dream_state_dir:
            return loaded
        hints_file = self.dream_state_dir / "drafter" / "router_hints.json"
        if hints_file.is_file():
            try:
                data = json.loads(hints_file.read_text(encoding="utf-8"))
                with self.lock:
                    self.dream_hints = data
                    raw_pins = data.get("prefix_pins") or {}
                    self.prefix_pins = {
                        str(k): int(v) % len(self.backends)
                        for k, v in raw_pins.items()
                        if self.backends
                    }
                    self.stats["dream_reloads"] += 1
                loaded = {
                    "reloaded": True,
                    "prefix_pins": len(self.prefix_pins),
                    "updated_at": data.get("updated_at"),
                }
            except Exception as exc:
                loaded = {"reloaded": False, "error": str(exc)}
        return loaded

    def check_health_all(self) -> list[dict[str, Any]]:
        out = []
        for b in self.backends:
            ok = False
            meta: dict[str, Any] = {}
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(f"{b.url}/health", timeout=2.0) as r:
                    ok = r.status == 200
                    if ok:
                        meta = json.loads(r.read().decode("utf-8", "replace"))
            except Exception:
                ok = False
            ms = round((time.perf_counter() - t0) * 1000.0, 2)
            with self.lock:
                b.healthy = ok
                b.last_check = time.time()
            out.append({
                "name": b.name,
                "url": b.url,
                "healthy": ok,
                "loaded": bool(meta.get("loaded", ok)),
                "max_context": meta.get("max_context"),
                "images": meta.get("images"),
                "health_ms": ms,
                "inflight": b.inflight,
                "total_requests": b.total_requests,
                "total_errors": b.total_errors,
            })
        return out

    def select_backend(self, prefix_key: str) -> BackendState:
        """Pick the prefix-affine healthy backend, overflowing if heavily skewed."""
        with self.lock:
            healthy = [b for b in self.backends if b.healthy] or list(self.backends)
            if len(healthy) == 1:
                chosen = healthy[0]
            else:
                digest = hashlib.blake2b(prefix_key.encode("utf-8", "ignore"), digest_size=8).digest()
                h_idx = int.from_bytes(digest, "big") % len(self.backends)
                h_hex = digest.hex()
                if h_hex in self.prefix_pins:
                    h_idx = self.prefix_pins[h_hex]
                preferred = self.backends[h_idx]
                min_inf = min(b.inflight for b in healthy)
                if preferred.healthy and preferred.inflight <= min_inf + 1:
                    chosen = preferred
                else:
                    chosen = min(healthy, key=lambda b: (b.inflight, b.total_requests))
            chosen.inflight += 1
            chosen.total_requests += 1
            return chosen

    def release_backend(self, b: BackendState, ok: bool, latency_ms: float) -> None:
        with self.lock:
            b.inflight = max(0, b.inflight - 1)
            if not ok:
                b.total_errors += 1
            else:
                b.avg_latency_ms = latency_ms if b.avg_latency_ms == 0 else (0.85 * b.avg_latency_ms + 0.15 * latency_ms)

    def record_trace(self, entry: dict[str, Any]) -> None:
        if not self.trace_dir:
            return
        try:
            day = time.strftime("%Y-%m-%d", time.gmtime())
            path = self.trace_dir / f"traces_{day}.jsonl"
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass


# Backward-compatible alias with DGX Spark stack
SparkClusterRouter = Qwen4Router


def _post_json(url: str, body: dict[str, Any], timeout: float = 300.0) -> tuple[int, bytes, dict[str, str]]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(), dict(resp.headers.items())
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers.items())


def _normalize_backend_body(payload: dict[str, Any]) -> dict[str, Any]:
    """Strip router-only keys and normalize model alias for Basalt backend."""
    clean = dict(payload)
    clean.pop("loop_depth", None)
    clean["model"] = BACKEND_MODEL_NAME
    return clean


def _build_pass2_body(orig_payload: dict[str, Any], pass1_content: str, pass1_reasoning: str) -> dict[str, Any]:
    """Construct KV-cache-friendly Pass 2 recurrent verification request on the same Basalt server."""
    orig_msgs = list(orig_payload.get("messages") or [])
    msgs = list(orig_msgs)
    msgs.append({"role": "assistant", "content": pass1_content})
    msgs.append({
        "role": "user",
        "content": (
            f"{LOOP_VERIFY_SYSTEM}\n\n"
            "Now inspect your previous answer above against every constraint and edge case in my first message. "
            "If it has ANY bug, edge-case failure, arithmetic mistake, wrong ordering, wrong character/sentence/line count, "
            "or constraint violation, fix it completely. If it is already 100% correct, reproduce it cleanly. "
            "Return ONLY the final answer in the exact format originally requested."
        ),
    })
    body = _normalize_backend_body(orig_payload)
    body["messages"] = msgs
    body["stream"] = False
    body["temperature"] = 0.0
    body["max_tokens"] = max(int(orig_payload.get("max_tokens") or 512), 512)
    return body


def run_recurrent_loop(
    router: Qwen4Router,
    backend: BackendState,
    orig_payload: dict[str, Any],
    loop_depth: int,
) -> tuple[int, dict[str, Any]]:
    """Execute opt-in d=2 recurrent verification & refinement loop on a KV-hot Basalt backend."""
    t0 = time.perf_counter()
    p1_body = _normalize_backend_body(orig_payload)
    p1_body["stream"] = False
    status1, raw1, _ = _post_json(f"{backend.url}/v1/chat/completions", p1_body)
    if status1 != 200:
        return status1, json.loads(raw1.decode("utf-8", "replace"))

    resp1 = json.loads(raw1.decode("utf-8", "replace"))
    choice1 = (resp1.get("choices") or [{}])[0]
    msg1 = choice1.get("message") or {}
    content1 = msg1.get("content") or ""
    reasoning1 = msg1.get("reasoning_content") or msg1.get("reasoning") or ""
    tool_calls1 = msg1.get("tool_calls") or []

    # Short-circuit tool calls, multimodal vision, or huge (>24K char) needle prompts
    # where Pass 1 already hits 100% (tools 6/6, vision 1/1, multi-needle 6/6)
    if tool_calls1 or has_multimodal_content(orig_payload) or estimate_prompt_chars(orig_payload) > 24000 or not content1.strip():
        with router.lock:
            router.stats["d2_short_circuits"] += 1
        resp1["model"] = orig_payload.get("model") or LOOP_MODEL_NAME
        resp1["qwen4_loop"] = {
            "depth_requested": loop_depth,
            "passes_executed": 1,
            "short_circuited": True,
            "backend": backend.name,
            "total_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }
        return 200, resp1

    p2_body = _build_pass2_body(orig_payload, content1, reasoning1)
    status2, raw2, _ = _post_json(f"{backend.url}/v1/chat/completions", p2_body)
    if status2 != 200:
        resp1["model"] = orig_payload.get("model") or LOOP_MODEL_NAME
        resp1["qwen4_loop"] = {
            "depth_requested": loop_depth,
            "passes_executed": 1,
            "fallback": True,
            "backend": backend.name,
        }
        return 200, resp1

    resp2 = json.loads(raw2.decode("utf-8", "replace"))
    choice2 = (resp2.get("choices") or [{}])[0]
    msg2 = choice2.get("message") or {}
    content2 = (msg2.get("content") or "").strip()
    revised = bool(content2 and content2 != content1.strip())
    if revised:
        with router.lock:
            router.stats["d2_revisions"] += 1

    final_resp = resp2 if content2 else resp1
    final_resp["model"] = orig_payload.get("model") or LOOP_MODEL_NAME

    u1 = resp1.get("usage") or {}
    u2 = resp2.get("usage") or {}
    if u1 and u2:
        final_resp["usage"] = {
            "prompt_tokens": int(u1.get("prompt_tokens", 0)),
            "completion_tokens": int(u1.get("completion_tokens", 0)) + int(u2.get("completion_tokens", 0)),
            "total_tokens": int(u1.get("prompt_tokens", 0)) + int(u1.get("completion_tokens", 0)) + int(u2.get("completion_tokens", 0)),
            "pass1_completion_tokens": int(u1.get("completion_tokens", 0)),
            "pass2_completion_tokens": int(u2.get("completion_tokens", 0)),
        }
    final_resp["qwen4_loop"] = {
        "depth_requested": loop_depth,
        "passes_executed": 2,
        "revised": revised,
        "backend": backend.name,
        "total_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }
    return 200, final_resp


def make_handler(router: Qwen4Router):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send_json(self, code: int, obj: Any) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path == "/health":
                health = router.check_health_all()
                loaded = any(h.get("loaded") for h in health)
                ctx = next((h.get("max_context") for h in health if h.get("max_context")), None)
                imgs = any(h.get("images") for h in health)
                self._send_json(200, {
                    "status": "ok" if loaded else "starting",
                    "loaded": loaded,
                    "model": BASE_MODEL_NAME,
                    "loop_alias": LOOP_MODEL_NAME,
                    "max_context": ctx,
                    "images": imgs,
                    "backends": len(router.backends),
                })
                return
            if self.path == "/v1/models":
                now = int(time.time())
                self._send_json(200, {
                    "object": "list",
                    "data": [
                        {"id": BASE_MODEL_NAME, "object": "model", "created": now, "owned_by": "bonellisystems", "loop_depth": 1},
                        {"id": LOOP_MODEL_NAME, "object": "model", "created": now, "owned_by": "bonellisystems", "loop_depth": 2},
                        {"id": BEST4_MODEL_NAME, "object": "model", "created": now, "owned_by": "bonellisystems", "tournament": "best4"},
                        {"id": R5_MODEL_NAME, "object": "model", "created": now, "owned_by": "bonellisystems", "tournament": "r5"},
                    ],
                })
                return
            if self.path in ("/v1/router/status", "/v1/cluster/status"):
                health = router.check_health_all()
                with router.lock:
                    st = dict(router.stats)
                    hints = dict(router.dream_hints)
                self._send_json(200, {
                    "model": BASE_MODEL_NAME,
                    "loop_alias": LOOP_MODEL_NAME,
                    "best4_alias": BEST4_MODEL_NAME,
                    "r5_alias": R5_MODEL_NAME,
                    "backends": health,
                    "stats": st,
                    "sim_compaction": router.sim_compactor.stats(),
                    "dreaming_hints": hints,
                })
                return
            self._send_json(404, {"error": f"not found: {self.path}"})

        def do_POST(self) -> None:
            clen = int(self.headers.get("Content-Length") or 0)
            raw_body = self.rfile.read(clen) if clen > 0 else b"{}"

            if self.path == "/v1/dream/reload":
                res = router.reload_dream_state()
                self._send_json(200, res)
                return

            # Transparent Anthropic /v1/messages passthrough (Claude Code compatibility)
            if self.path == "/v1/messages":
                backend = router.select_backend("anthropic")
                t0 = time.perf_counter()
                ok = False
                try:
                    with router.lock:
                        router.stats["anthropic_requests"] += 1
                    fwd_headers = {"Content-Type": "application/json", "Connection": "close"}
                    for h in ("anthropic-version", "x-api-key", "authorization", "anthropic-beta"):
                        v = self.headers.get(h)
                        if v:
                            fwd_headers[h] = v
                    conn = http.client.HTTPConnection(backend.parsed.hostname, backend.parsed.port or 80, timeout=300)
                    conn.request("POST", "/v1/messages", body=raw_body, headers=fwd_headers)
                    upstream = conn.getresponse()
                    ok = upstream.status == 200
                    ctype = upstream.getheader("Content-Type") or "application/json"
                    if "event-stream" in ctype.lower():
                        self.send_response(upstream.status)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Cache-Control", "no-cache")
                        self.send_header("Connection", "close")
                        self.end_headers()
                        while True:
                            chunk = _read_stream_chunk(upstream, 4096)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            self.wfile.flush()
                        conn.close()
                    else:
                        body = upstream.read()
                        conn.close()
                        self.send_response(upstream.status)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                finally:
                    router.release_backend(backend, ok, (time.perf_counter() - t0) * 1000.0)
                return

            if self.path not in ("/v1/chat/completions", "/v1/completions"):
                self._send_json(404, {"error": f"unsupported endpoint: {self.path}"})
                return

            try:
                payload = json.loads(raw_body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
            except Exception as exc:
                self._send_json(400, {"error": f"invalid JSON: {exc}"})
                return

            stripped = sanitize_special_tokens(payload)
            if stripped:
                with router.lock:
                    router.stats["spoof_tokens_stripped"] += stripped

            sim_info = None
            if self.path == "/v1/chat/completions" and isinstance(payload.get("messages"), list):
                sim_hdr = self.headers.get("X-Qwen4-Sim-Compact") or self.headers.get("x-qwen4-sim-compact")
                if payload.get("sim_compact") or sim_hdr == "1" or estimate_prompt_chars(payload) > 420_000:
                    skey = payload.get("session_id") or self.headers.get("X-Qwen4-Session-Id")
                    new_msgs, sim_info = router.sim_compactor.compact(payload["messages"], session_key=skey)
                    payload["messages"] = new_msgs
                    if sim_info.get("compacted"):
                        with router.lock:
                            router.stats["sim_compactions"] += 1

            prefix_key = extract_prefix_key(payload)
            prefix_hash = hashlib.blake2b(prefix_key.encode("utf-8", "ignore"), digest_size=8).hexdigest()
            t_n, t_refine = tournament_mode(payload) if self.path == "/v1/chat/completions" else (0, False)
            loop_depth = is_loop_requested(payload, self.headers) if self.path == "/v1/chat/completions" else 1
            stream = bool(payload.get("stream", False))
            backend = router.select_backend(prefix_key)
            t0 = time.perf_counter()
            ok = False
            try:
                if t_n > 0:
                    with router.lock:
                        router.stats["tournament_requests"] += 1

                    def _call_one(req_body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
                        st_code, raw_b, _ = _post_json(
                            f"{backend.url}/v1/chat/completions", _normalize_backend_body(req_body)
                        )
                        try:
                            return st_code, json.loads(raw_b.decode("utf-8", "replace"))
                        except Exception:
                            return st_code, {"error": raw_b.decode("utf-8", "replace")}

                    code, resp_obj = run_best_of_n_tournament(payload, _call_one, n_candidates=t_n, refine_top=t_refine)
                    if sim_info is not None and isinstance(resp_obj, dict):
                        resp_obj["x_qwen4_sim"] = sim_info
                    ok = code == 200
                    self._send_json(code, resp_obj)
                    return

                if loop_depth >= 2:
                    with router.lock:
                        router.stats["d2_loop_requests"] += 1
                    if stream:
                        p1_body = _normalize_backend_body(payload)
                        p1_body["stream"] = False
                        status1, raw1, _ = _post_json(f"{backend.url}/v1/chat/completions", p1_body)
                        if status1 != 200:
                            self._send_json(status1, json.loads(raw1.decode("utf-8", "replace")))
                            return
                        resp1 = json.loads(raw1.decode("utf-8", "replace"))
                        msg1 = ((resp1.get("choices") or [{}])[0]).get("message") or {}
                        content1 = msg1.get("content") or ""
                        reasoning1 = msg1.get("reasoning_content") or msg1.get("reasoning") or ""
                        tool_calls1 = msg1.get("tool_calls") or []
                        if tool_calls1 or has_multimodal_content(payload) or estimate_prompt_chars(payload) > 24000 or not content1.strip():
                            with router.lock:
                                router.stats["d2_short_circuits"] += 1
                            self.send_response(200)
                            self.send_header("Content-Type", "text/event-stream")
                            self.send_header("Cache-Control", "no-cache")
                            self.send_header("Connection", "close")
                            self.end_headers()
                            chunk = {
                                "id": resp1.get("id", f"loop-{int(time.time()*1000)}"),
                                "object": "chat.completion.chunk",
                                "created": resp1.get("created", int(time.time())),
                                "model": payload.get("model") or LOOP_MODEL_NAME,
                                "choices": [{"index": 0, "delta": {"role": "assistant", "content": content1}, "finish_reason": "stop"}],
                                "usage": resp1.get("usage"),
                            }
                            self.wfile.write(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode("utf-8"))
                            self.wfile.flush()
                            ok = True
                            return
                        p2_body = _build_pass2_body(payload, content1, reasoning1)
                        p2_body["stream"] = True
                        if payload.get("stream_options"):
                            p2_body["stream_options"] = payload["stream_options"]
                        p2_bytes = json.dumps(p2_body).encode("utf-8")
                        conn = http.client.HTTPConnection(backend.parsed.hostname, backend.parsed.port or 80, timeout=300)
                        conn.request("POST", "/v1/chat/completions", body=p2_bytes, headers={"Content-Type": "application/json", "Connection": "close"})
                        upstream = conn.getresponse()
                        ok = upstream.status == 200
                        self.send_response(upstream.status)
                        self.send_header("Content-Type", upstream.getheader("Content-Type") or "text/event-stream")
                        self.send_header("Cache-Control", "no-cache")
                        self.send_header("Connection", "close")
                        self.end_headers()
                        while True:
                            chunk = _read_stream_chunk(upstream, 4096)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            self.wfile.flush()
                        conn.close()
                        if ok:
                            router.record_trace({
                                "ts": time.time(),
                                "mode": "loop_d2_stream",
                                "backend": backend.name,
                                "prefix_hash": prefix_hash,
                                "prefix_preview": prefix_key[:240],
                                "prompt_tokens": (resp1.get("usage") or {}).get("prompt_tokens", 0),
                                "completion_tokens": (resp1.get("usage") or {}).get("completion_tokens", 0),
                                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                            })
                        return

                    code, resp_obj = run_recurrent_loop(router, backend, payload, loop_depth)
                    ok = code == 200
                    self._send_json(code, resp_obj)
                    if ok:
                        router.record_trace({
                            "ts": time.time(),
                            "mode": "loop_d2",
                            "backend": backend.name,
                            "prefix_hash": prefix_hash,
                            "prefix_preview": prefix_key[:240],
                            "prompt_tokens": (resp_obj.get("usage") or {}).get("prompt_tokens", 0),
                            "completion_tokens": (resp_obj.get("usage") or {}).get("completion_tokens", 0),
                            "revised": (resp_obj.get("qwen4_loop") or {}).get("revised", False),
                            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                        })
                    return

                # Fast path: d=1 zero-overhead streaming or non-streaming passthrough
                with router.lock:
                    router.stats["d1_requests"] += 1
                fwd = _normalize_backend_body(payload)
                fwd_bytes = json.dumps(fwd).encode("utf-8")

                conn = http.client.HTTPConnection(backend.parsed.hostname, backend.parsed.port or 80, timeout=300)
                conn.request("POST", self.path, body=fwd_bytes, headers={"Content-Type": "application/json", "Connection": "close"})
                upstream = conn.getresponse()
                ok = upstream.status == 200
                if stream:
                    self.send_response(upstream.status)
                    self.send_header("Content-Type", upstream.getheader("Content-Type") or "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    while True:
                        chunk = _read_stream_chunk(upstream, 4096)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        self.wfile.flush()
                    conn.close()
                    if ok:
                        router.record_trace({
                            "ts": time.time(),
                            "mode": "d1_stream",
                            "backend": backend.name,
                            "prefix_hash": prefix_hash,
                            "prefix_preview": prefix_key[:240],
                            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                        })
                else:
                    body = upstream.read()
                    conn.close()
                    self.send_response(upstream.status)
                    self.send_header("Content-Type", upstream.getheader("Content-Type") or "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    if ok:
                        try:
                            j = json.loads(body.decode("utf-8", "replace"))
                            u = j.get("usage") or {}
                            router.record_trace({
                                "ts": time.time(),
                                "mode": "d1",
                                "backend": backend.name,
                                "prefix_hash": prefix_hash,
                                "prefix_preview": prefix_key[:240],
                                "prompt_tokens": u.get("prompt_tokens", 0),
                                "completion_tokens": u.get("completion_tokens", 0),
                                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                            })
                        except Exception:
                            pass
            finally:
                router.release_backend(backend, ok, (time.perf_counter() - t0) * 1000.0)

    return Handler


def main() -> int:
    sdir = default_state_dir()
    ap = argparse.ArgumentParser(description="Qwen4-35B-A3B RTX 5090 Prefix-Aware Gateway + Opt-In Looping (d=2)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--backends", default="http://127.0.0.1:8091", help="Comma-separated Basalt backend URL(s)")
    ap.add_argument("--trace-dir", default=str(sdir / "traces"))
    ap.add_argument("--dream-state-dir", default=str(sdir))
    args = ap.parse_args()

    backends = [u.strip() for u in args.backends.split(",") if u.strip()]
    router = Qwen4Router(
        backends=backends,
        trace_dir=Path(args.trace_dir) if args.trace_dir else None,
        dream_state_dir=Path(args.dream_state_dir) if args.dream_state_dir else None,
    )
    router.check_health_all()
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(router))
    print(f"qwen4_router listening on http://{args.host}:{args.port} -> {backends}", flush=True)
    print(f"  d=1 (zero-overhead): {BASE_MODEL_NAME}", flush=True)
    print(f"  d=2 (opt-in loop)  : {LOOP_MODEL_NAME}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
