#!/usr/bin/env python3
"""Sanity-Gated Execution-Verified Best-of-N / -r5 Test-Time Superintelligence Tournament.

Zero extra VRAM (100% frozen weights): leverages Basalt's continuous batching to generate
diverse candidates in parallel, verifies Python code blocks via AST safety check + isolated
subprocess execution, validates JSON outputs, checks math/MCQ self-consistency, and breaks
ties with a deterministic temperature=0.0 verifier pass.
"""
from __future__ import annotations

import ast
import collections
import concurrent.futures
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

FORBIDDEN_IMPORTS = {
    "os", "sys", "subprocess", "shutil", "socket", "http", "urllib", "requests",
    "pathlib", "ctypes", "multiprocessing", "signal", "importlib", "builtins", "io",
}
FORBIDDEN_CALLS = {
    "open", "exec", "eval", "compile", "__import__", "input", "breakpoint", "exit", "quit",
}

CODE_FENCE_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
BOXED_RE = re.compile(r"\\boxed\{([^{}]+)\}")
JSON_FENCE_RE = re.compile(r"```(?:json)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_python_blocks(text: str) -> list[str]:
    blocks = [m.group(1).strip() for m in CODE_FENCE_RE.finditer(text or "") if m.group(1).strip()]
    if not blocks and text and ("def " in text or "class " in text):
        try:
            ast.parse(text.strip())
            blocks.append(text.strip())
        except SyntaxError:
            pass
    return blocks


def is_safe_python_ast(code: str) -> tuple[bool, str]:
    """Static AST gate: reject any dangerous I/O, OS, network, or dynamic-exec construct."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, f"syntax_error: {exc.msg} (line {exc.lineno})"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in FORBIDDEN_IMPORTS:
                    return False, f"forbidden_import:{root}"
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root in FORBIDDEN_IMPORTS:
                return False, f"forbidden_import:{root}"
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                return False, f"forbidden_call:{node.func.id}"
            if isinstance(node.func, ast.Attribute) and node.func.attr.startswith("__"):
                return False, f"forbidden_dunder:{node.func.attr}"
    return True, "ok"


def run_sandboxed_python(code: str, extra_tests: str = "", timeout_s: float = 2.0) -> dict[str, Any]:
    """Verify syntax + safe AST + isolated subprocess execution."""
    safe, reason = is_safe_python_ast(code)
    if not safe:
        return {"parsed": not reason.startswith("syntax_error"), "safe": False, "passed": False, "reason": reason}

    script = code
    if extra_tests.strip():
        script = f"{code}\n\n# --- verification checks ---\n{extra_tests}\n"

    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tmp:
        tmp.write(script)
        tmp_path = Path(tmp.name)

    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-S", str(tmp_path)],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        ok = proc.returncode == 0
        return {
            "parsed": True,
            "safe": True,
            "passed": ok,
            "returncode": proc.returncode,
            "stderr": (proc.stderr or "")[-400:],
            "has_assert": ("assert " in script),
        }
    except subprocess.TimeoutExpired:
        return {"parsed": True, "safe": True, "passed": False, "reason": "timeout"}
    except Exception as exc:
        return {"parsed": True, "safe": True, "passed": False, "reason": str(exc)}
    finally:
        tmp_path.unlink(missing_ok=True)


def extract_json_validity(text: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return False
    m = JSON_FENCE_RE.search(raw)
    candidate = m.group(1).strip() if m else raw
    try:
        json.loads(candidate)
        return True
    except Exception:
        return False


def normalize_short_answer(text: str) -> str:
    raw = (text or "").strip()
    if not raw:
        return ""
    boxed = BOXED_RE.findall(raw)
    if boxed:
        return boxed[-1].strip().lower()
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    tail = lines[-1] if lines else raw
    return re.sub(r"\s+", " ", tail).strip().lower()[:160]


def score_candidate(
    text: str,
    expect_json: bool = False,
    expect_code: bool = False,
    prompt_tests: str = "",
) -> dict[str, Any]:
    """Deterministic sanity & execution verifier for a single candidate response."""
    score = 0.0
    details: dict[str, Any] = {"len": len(text or "")}
    if not (text or "").strip():
        return {"score": -100.0, "details": details}

    if expect_json:
        valid_json = extract_json_validity(text)
        details["valid_json"] = valid_json
        score += 10.0 if valid_json else -10.0

    blocks = extract_python_blocks(text)
    if blocks and (expect_code or "def " in blocks[0] or "assert " in blocks[0]):
        best_exec = None
        for blk in blocks:
            res = run_sandboxed_python(blk, extra_tests=prompt_tests)
            if best_exec is None or (res["passed"] and not best_exec["passed"]):
                best_exec = res
        details["code_exec"] = best_exec
        if best_exec and best_exec.get("passed"):
            score += 12.0 + (2.0 if best_exec.get("has_assert") else 0.0)
        elif best_exec and best_exec.get("parsed"):
            score += 1.0 if best_exec.get("safe") else -3.0
        else:
            score -= 8.0

    details["norm_answer"] = normalize_short_answer(text)
    return {"score": score, "details": details}


def run_best_of_n_tournament(
    payload: dict[str, Any],
    call_backend: Callable[[dict[str, Any]], tuple[int, dict[str, Any]]],
    n_candidates: int = 4,
    refine_top: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Run a parallel N-candidate sanity-gated tournament over Basalt."""
    t0 = time.perf_counter()
    n_candidates = max(2, min(int(n_candidates), 6))
    temps = [0.0, 0.35, 0.55, 0.70, 0.45, 0.65][:n_candidates]

    msgs = payload.get("messages") or []
    user_blob = " ".join(str(m.get("content", "")) for m in msgs if m.get("role") == "user").lower()
    expect_json = (
        isinstance(payload.get("response_format"), dict)
        or "valid json" in user_blob
        or "json object" in user_blob
        or "json array" in user_blob
    )
    expect_code = any(k in user_blob for k in ("python", "def ", "function", "algorithm", "code", "implement"))

    def gen_one(idx: int, temp: float) -> tuple[int, int, dict[str, Any]]:
        req = dict(payload)
        req["stream"] = False
        req["temperature"] = temp
        req["seed"] = int(payload.get("seed", 42)) + idx * 97
        status, body = call_backend(req)
        return idx, status, body

    results: list[tuple[int, int, dict[str, Any]]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=n_candidates) as ex:
        futs = [ex.submit(gen_one, i, t) for i, t in enumerate(temps)]
        for f in concurrent.futures.as_completed(futs):
            results.append(f.result())
    results.sort(key=lambda x: x[0])

    valid: list[tuple[int, dict[str, Any], str, dict[str, Any]]] = []
    for idx, status, body in results:
        if status == 200 and isinstance(body, dict) and body.get("choices"):
            content = str((body["choices"][0].get("message") or {}).get("content") or "")
            sc = score_candidate(content, expect_json=expect_json, expect_code=expect_code)
            valid.append((idx, body, content, sc))

    if not valid:
        first_status, first_body = results[0][1], results[0][2]
        return first_status, first_body

    # Self-consistency majority bonus on normalized final answer
    norm_counts = collections.Counter(v[3]["details"]["norm_answer"] for v in valid if v[3]["details"]["norm_answer"])
    scored: list[tuple[float, int, dict[str, Any], str, dict[str, Any]]] = []
    for idx, body, content, sc in valid:
        ans = sc["details"]["norm_answer"]
        consensus_bonus = 2.5 * (norm_counts[ans] - 1) if ans else 0.0
        total_sc = sc["score"] + consensus_bonus
        scored.append((total_sc, idx, body, content, sc))

    # Highest score wins; deterministic tie-break prefers lowest candidate index (temp=0.0 first)
    scored.sort(key=lambda x: (-x[0], x[1]))
    winner_score, winner_idx, winner_body, winner_text, winner_sc = scored[0]

    # Optional -r5 synthesis/refinement pass when top-2 disagree and refine_top=True
    refined = False
    if refine_top and len(scored) >= 2 and scored[0][3].strip() != scored[1][3].strip():
        ref_msgs = list(msgs) + [
            {
                "role": "system",
                "content": (
                    "Synthesize and verify the single best final answer from these two candidate solutions. "
                    "Fix any edge cases or errors and output ONLY the final verified answer."
                ),
            },
            {
                "role": "user",
                "content": f"Candidate A:\n{scored[0][3]}\n\nCandidate B:\n{scored[1][3]}",
            },
        ]
        ref_req = dict(payload)
        ref_req["messages"] = ref_msgs
        ref_req["stream"] = False
        ref_req["temperature"] = 0.0
        r_status, r_body = call_backend(ref_req)
        if r_status == 200 and isinstance(r_body, dict) and r_body.get("choices"):
            r_text = str((r_body["choices"][0].get("message") or {}).get("content") or "")
            r_sc = score_candidate(r_text, expect_json=expect_json, expect_code=expect_code)
            if r_sc["score"] >= winner_sc["score"]:
                winner_body = r_body
                winner_score = r_sc["score"]
                winner_sc = r_sc
                refined = True

    out = dict(winner_body)
    out["x_qwen4_tournament"] = {
        "mode": "r5" if refine_top else f"best{n_candidates}",
        "candidates_total": n_candidates,
        "candidates_valid": len(valid),
        "winner_idx": winner_idx,
        "winner_score": round(winner_score, 3),
        "refined": refined,
        "code_passes": sum(1 for _, _, _, s in valid if (s["details"].get("code_exec") or {}).get("passed")),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }
    return 200, out
