#!/usr/bin/env python3
"""Property & unit tests for Qwen4-35B-A3B RTX 5090 router, opt-in d=2 looping, and Nighttime Dreaming."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "router"))
sys.path.insert(0, str(ROOT / "dreaming"))

import qwen4_router as R  # noqa: E402
from tier1_memory import run_tier1  # noqa: E402
from tier2_drafter import run_tier2  # noqa: E402
from tier3_lora import _parse_suite_fraction, run_tier3  # noqa: E402


class TestRouterInvariants(unittest.TestCase):
    def test_prefix_hash_determinism_and_affinity(self):
        router = R.Qwen4Router(["http://b1:8091", "http://b2:8091"])
        payload = {
            "model": "qwen4-35b-a3b",
            "messages": [
                {"role": "system", "content": "You are a CUDA Blackwell engineer."},
                {"role": "user", "content": "Explain NVFP4 block scaling."},
            ],
        }
        key = R.extract_prefix_key(payload)
        chosen = []
        for _ in range(10):
            b = router.select_backend(key)
            chosen.append(b.name)
            router.release_backend(b, True, 25.0)
        self.assertEqual(len(set(chosen)), 1, "Same KV prefix must deterministically hit the same backend when idle")

    def test_load_spillover_and_failover(self):
        router = R.Qwen4Router(["http://b1:8091", "http://b2:8091", "http://b3:8091"])
        router.backends[0].healthy = False
        for i in range(30):
            b = router.select_backend(f"prompt-{i}")
            self.assertNotEqual(b.name, "basalt1")
            router.release_backend(b, True, 10.0)

        router.backends[0].healthy = True
        key = "hot-shared-system-prompt"
        b1 = router.select_backend(key)
        b2 = router.select_backend(key)
        b3 = router.select_backend(key)
        self.assertEqual(b1.name, b2.name)
        self.assertNotEqual(b3.name, b1.name, "Third simultaneous request on one backend should spill over")
        for b in (b1, b2, b3):
            router.release_backend(b, True, 10.0)

    def test_loop_depth_opt_in_invariants(self):
        self.assertEqual(R.is_loop_requested({"model": "qwen4-35b-a3b"}, {}), 1)
        self.assertEqual(R.is_loop_requested({"model": "qwen4-35b-a3b-loop"}, {}), 2)
        self.assertEqual(R.is_loop_requested({"model": "qwen4-35b-a3b", "loop_depth": 2}, {}), 2)
        self.assertEqual(R.is_loop_requested({"model": "qwen4-35b-a3b"}, {"X-Qwen4-Loop-Depth": "2"}), 2)
        self.assertEqual(R.is_loop_requested({"model": "qwen4-35b-a3b", "loop_depth": 99}, {}), 3)
        self.assertEqual(R.is_loop_requested({"model": "qwen4-35b-a3b", "loop_depth": 0}, {}), 1)

    def test_d1_normalization_strips_router_only_fields(self):
        body = {"model": "qwen4-35b-a3b-loop", "loop_depth": 2, "messages": [{"role": "user", "content": "hi"}], "temperature": 0.0}
        clean = R._normalize_backend_body(body)
        self.assertNotIn("loop_depth", clean)
        self.assertEqual(clean["model"], R.BACKEND_MODEL_NAME)
        self.assertEqual(clean["temperature"], 0.0)


class TestDreamingInvariants(unittest.TestCase):
    def _make_cfg(self, tmp: Path) -> dict:
        return {
            "general": {"tier": 2, "tier3_opt_in": False},
            "cluster": {"router_url": "http://127.0.0.1:1", "model_alias": "qwen4-35b-a3b", "num_backends": 1},
            "paths": {
                "state_dir": str(tmp / "state"),
                "traces_dir": str(tmp / "state/traces"),
                "memory_dir": str(tmp / "state/memory"),
                "reports_dir": str(tmp / "state/reports"),
                "adapters_dir": str(tmp / "state/adapters"),
            },
            "tier1": {"prewarm_kv_cache": False, "max_prewarm_prefixes": 4},
            "tier2": {"run_canary": False, "min_canary_tok_s": 250.0, "min_enforced_power_w": 150.0},
            "tier3": {"min_51check_score": 50},
        }

    def test_tier1_and_tier2_consolidation_and_hot_reload(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = self._make_cfg(tmp)
            tdir = Path(cfg["paths"]["traces_dir"])
            tdir.mkdir(parents=True)
            traces = [
                {"ts": 1, "mode": "d1", "prefix_hash": "aaa111", "prefix_preview": "sys:code", "prompt_tokens": 500},
                {"ts": 2, "mode": "d1", "prefix_hash": "aaa111", "prefix_preview": "sys:code", "prompt_tokens": 600},
                {"ts": 3, "mode": "loop_d2", "prefix_hash": "bbb222", "prefix_preview": "sys:math", "prompt_tokens": 400, "revised": True},
            ]
            (tdir / "traces_2026-12-06.jsonl").write_text("\n".join(json.dumps(x) for x in traces) + "\n", encoding="utf-8")

            r1 = run_tier1(cfg, dry_run=False)
            self.assertEqual(r1["status"], "ok")
            self.assertEqual(r1["downtime_s"], 0.0)
            self.assertEqual(r1["traces_scanned"], 3)
            self.assertEqual(r1["unique_prefixes"], 2)
            self.assertEqual(r1["d2_revisions_logged"], 1)

            r2 = run_tier2(cfg, dry_run=False)
            self.assertEqual(r2["status"], "ok")
            self.assertEqual(r2["downtime_s"], 0.0)
            self.assertTrue(r2["promoted"])
            self.assertEqual(r2["prefix_pins"], 2)

            router = R.Qwen4Router(["http://127.0.0.1:8091"], dream_state_dir=Path(cfg["paths"]["state_dir"]))
            self.assertEqual(len(router.prefix_pins), 2)

    def test_tier3_requires_explicit_opt_in_and_parses_both_schemas(self):
        self.assertEqual(_parse_suite_fraction("6/6", 6), (6, 6))
        self.assertEqual(_parse_suite_fraction({"passed": 5, "total": 6}, 6), (5, 6))
        with tempfile.TemporaryDirectory() as td:
            cfg = self._make_cfg(Path(td))
            r3 = run_tier3(cfg, accept_downtime=False, dry_run=False)
            self.assertEqual(r3["status"], "skipped_opt_in_required")
            self.assertFalse(r3["promoted"])
            r3_dry = run_tier3(cfg, accept_downtime=True, dry_run=True)
            self.assertEqual(r3_dry["status"], "dry_run_ok")
            self.assertFalse(r3_dry["promoted"])


if __name__ == "__main__":
    unittest.main()
