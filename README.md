# Qwen4-35B-A3B on RTX 5090 Laptop (24 GB VRAM) — Wave 2 Overlord (`basalt-overlord` + Zero-GIL C++20)

![NVIDIA RTX 5090 Laptop 24 GB — Qwen4-35B-A3B Wave 2 Overlord Retina Card](assets/rtx5090-overlord-wave2-card.png)

Reproducible native Windows 11 recipe, custom `sm_120` CUDA patch (`patches/basalt-overlord-sm120.patch`), Zero-GIL C++20 P-core router (`router-cpp/`), Sticky Epoch-Watermark `SIM` context compaction, execution-verified `-best4`/`-r5` tournament, opt-in `d=2` recurrent verification looping, Nighttime Dreaming (Tiers 1–3), and adversarial torture receipts for running **[Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B)** with **all 10,240/10,240 MoE experts resident in 24 GB VRAM**, **512K `int8` or 1M `nvfp4` elastic KV context**, **16 concurrent SLO slots**, **lossless compact RadixArk DFlash2 + Dual-SAM drafting**, and **dynamic `0 MiB`-idle GPU vision** on a single **NVIDIA GeForce RTX 5090 Laptop GPU (24 GB, Blackwell `GB203` `sm_120`, 64 MB L2, 175 W)**.

> **Tested hardware:** Lenovo Legion Pro 7 16IAX10H (`83F5`), Intel Core Ultra 9 275HX (`8` P-cores + `16` E-cores), RTX 5090 Laptop GPU (`24,463 MiB` GDDR7 @ `14,301 MHz` / `896 GB/s`, `sm_120`, `82` SMs, `64.0 MiB` L2 / `40.0 MiB` persisting L2, PCIe Gen5 x16 `55.2 GB/s` H2D, `150 W` cTGP + `25 W` Dynamic Boost = `175 W`, driver `616.92` + `nvpcf.sys`, CUDA `13.2.78`), 64 GB DDR5 (`90.1 GB/s`), NVMe SSD, Native Windows 11 Pro 25H2.

---

## Apples-to-Apples Wave 2 Summary (RTX 5090 Laptop 24 GB @ 175 W)

| Category | Metric | Wave 1 (`9c51e137b`) | **Wave 2 Overlord (`83d7602eb`)** | Delta / Receipt |
| :--- | :--- | :---: | :---: | :--- |
| **Official `basalt-bench` (512K `int8`, `lossy: []`)** | Token-weighted (`conv+struct+prose`) | `435.8 tok/s` | **`518.3 tok/s`** | **+18.9%** (+56.9% vs `PR #1301` `330.3`) · [`w2_overlord_final_512k_int8.json`](results/w2_overlord_final_512k_int8.json) |
| **Official `basalt-bench` (512K `int8`, `lossy: []`)** | `struct` / `conv` / `prose` / `grammar` | `591.5 / 246.1 / 224.4 / —` | **`686.2 / 309.3 / 274.7 / 326.5`** | **+16% to +26%**, `draft_oh 2.76 → 0.80–0.94 ms` |
| **Official `basalt-bench` (1M `nvfp4` KV, `lossy: []`)** | Weighted (`struct` / `conv` / `prose` / `grammar`) | `450.8` (`594.3 / 238.6 / 220.9`) | **`507.5`** (**`675.2 / 317.6 / 267.3 / 353.9`**) | **+12.6% decode**, **+68.4% 64K prefill** (`10,736 eng` / `10,482 wall`) · [`w2_overlord_final_1m_nvfp4.json`](results/w2_overlord_final_1m_nvfp4.json) |
| **51-Check Suite (`d=1`, 512K `int8`, Zero-GIL C++20)** | Code / JSON / Prose / Think (`T=1.0`) | `403.1 / 436.9 / 247.3 / 364.9` | **`473.5 / 498.3 / 296.9 / 453.8`** | **+14% to +24%**, full suite `45.5 s → 37.2 s` (`-18.2%`) · [`w2_overlord_51check_d1.json`](results/w2_overlord_51check_d1.json) |
| **Cold Long-Context Prefill (27K → 332K)** | `27K` / `64K (I8 / 1M)` / `80K` / `332K` | `8.3K / 8.6K / 6.4K / 8.4K / —` | **`9.7K / 10.1K / 10.7K / 9.3K / 8.8K`** | `332,750` tok: **3/3 exact needles**, `250.4 tok/s` decode, `23,534 MiB` peak VRAM · [`w2_overlord_256k_needle.json`](results/w2_overlord_256k_needle.json) |
| **MAX Goodput SLO (`p95 < 2.0s` & `≥ 15 t/s/u`)** | 16-slot `131K int8` jagged ladder (`c=1..64`) | `4` slots unverified under saturation | **`c=16` MAX SLO** (`487.6` agg, `1.44s` p95, `34.9` min / `62.1` mean t/s) | Peak agg **`501.9 tok/s`** @ `c=64` (`48` ok + `16` clean `429`), flat `22,838 MiB` VRAM, cliff `c=17` · [`w2_jagged_slo.json`](results/w2_jagged_slo.json), [`w2_jagged_cliff.json`](results/w2_jagged_cliff.json) |
| **Intelligence, Parity & Constrained JSON** | 51-check `d=1` / Greedy Parity / GBNF JSON | `50/51` (`7/8` code), `51/51` `d=2` | **`50/51` (`8/8` code)** · **`8/8` bit-exact** · **`50/50` GBNF (`620–668 t/s`)** | `0` tag leaks, `0.370 s` dynamic GPU vision (`0 MiB` idle), `723 tok/s` `d=2` P2 · [`w2_parity_overlord.json`](results/w2_parity_overlord.json), [`w2_json_torture_50.json`](results/w2_json_torture_50.json) |
| **Adversarial Chaos & Silicon Gates** | 10K Chaos / `memcheck` / SASS Audit | Not run | **`10,000/10,000` (`0` 5xx, `0` leaks, `0` spoofs, `400/400` greedy)** | `compute-sanitizer memcheck`: **`0` errors (`exit=0`)**; SASS (`3,916` kernels): **`0 LOCAL`, `0` odd-`UR` `LDGSTS`** · [`w2_chaos_10k.json`](results/w2_chaos_10k.json) |
| **30-Minute Dynamic Boost Thermal/Power Soak** | `1,801.8 s` continuous (`1,747` reqs, `894,464` toks) | Not run | **`496.99 tok/s` sustained** (`133.8 W`, `3.714 tok/J`, `1,934 MHz`, `77 °C` max) | **`0.00 MiB` VRAM drift** (`22,836 MiB` flat), **`0.076%`** C++20 router CPU, `minEnf=173.7 W`, `0` errors · [`w2_thermal_soak_30m.json`](results/w2_thermal_soak_30m.json) |
| **VRAM Efficiency (`512K int8`, Vision ON)** | Idle VRAM / Free headroom | `21,510 MiB` (`2,953 MiB` free) | **`20,530 MiB` (`3,933 MiB` free)** | **`-980 MiB` VRAM reclaimed** (`149 MiB` NVFP4/Q8 DFlash2 + `49 MiB` compact plain `int8` draft head) |

---

## Wave 2 Overlord Engineering Wins (`patches/basalt-overlord-sm120.patch`)

Built cleanly on upstream Basalt `v0.8.0` (`2d308e504e` → `83d7602eb`, 16 files, `0 LOCAL` spills across `3,916` kernels, `0` odd-`UR` `LDGSTS`, `0` `compute-sanitizer memcheck` errors):

1. **Triple DFlash2 Compression & Compact Plain `int8` Draft Head (`2.76 ms → 0.80–0.94 ms`, `-980 MiB` VRAM):**
   - Auto-loads `data/draft-vocab/qwen4-mtp.txt` (`24,000` listed tokens + `1,024` dynamic prompt rows) to shortlist selector codebooks (`242.5 → 23.4 MiB`, **-219 MiB VRAM**).
   - Compacts DFlash2 projections on-the-fly at load into **`NVFP4_PLANES` (36 tensors) + `Q8` planes (11 BF16 conv/selector tensors)** in **`149.0 MiB` VRAM** (down from `524 MiB` Q8 / `754 MiB` BF16) with fused `wg::Epilogue::SwiGLU` and CUDA 13 odd-`UR`-safe `cp.async.cg ... L2::evict_first`.
   - Extracts a contiguous **`49.0 MiB` plain `int8` draft head (`25,088` rows)** directly from the untouched `Q8_0` target LM head (`q80p_rows_to_i8_compact` + `compact_plain` `topk_sliced_kernel` with fast bit-exact `i8x2_to_bf16x2` and PDL overlap) — **`10.6×` less draft LM-head GDDR7 traffic** with **`0.000000` target IQ drift** (`8/8` greedy bit-exact vs stock `v0.8.0`).
2. **Tier 3 `64 MiB` (`40 MiB` Persisting) L2 SRAM Pinning (`cudaAccessPolicyWindow`):**
   - Autonomous 10-candidate `NVML` evolution sweep ([bench/evolve_sm120.py](bench/evolve_sm120.py), [results/w2_evolution_sm120.json](results/w2_evolution_sm120.json)) crowned **`l2_persist_target=3, l2_persist_mib=40`** (pinning the 30-layer FP32 Gated DeltaNet recurrent state persistently in L2 SRAM across verify steps: **`517.8 → 518.3 tok/s`**, **`3.82–3.92 tok/J`**) while leaving 24 MiB of L2 for streaming weights and the compact draft head.
3. **Startup CUDA Graph Pre-Capture (`0` Runtime Draft Graph Captures & Deadlock-Free Multi-Slot):**
   - Pre-captures lane-0 DFlash2 commit (`n=1..8`, explicitly `cudaGraphUpload`-ed) and both solo draft graphs (`greedy=1`, `87` nodes / `81` PDL; `greedy=0`, `83` nodes / `79` PDL) inside `Engine::warm_dflash2_commit()`, eliminating cold-start capture pauses (`conv 295.4 → 309.3 tok/s`) and preventing `early_` stream capture deadlocks on `sess > 0` in 16-slot batch mode.
4. **Zero-VRAM CPU `Dual-SAM` Suffix Automaton (`BASALT_SAM=1`):**
   - Integrated directly into Basalt's `SuffixDrafter` (`include/basalt/core/sam_drafter.hpp`), adding **+1.6 tok/s** and **+3.1% `tok/J`** even on non-repetitive benchmarks with `0 MiB` VRAM and `0` logprob drift.
5. **Zero-GIL C++20 P-Core Router (`router-cpp/qwen4_router_cpp.cpp`) + `SIM` Compaction + `-best4`/`-r5`:**
   - Native Windows Winsock2 96-worker C++20 gateway pinned to Intel 275HX P-cores (`0.076%` mean CPU across the 30-min soak, `0.00%` Python main CPU), strict `<|im_start|>`/`<|im_end|>`/`<|endoftext|>` anti-spoofing (`400`), malformed JSON (`400`), oversized body (`413` graceful `SD_SEND`), stale keep-alive auto-retry (`0` 5xx across `10,000` chaos clients), and deterministic `429` admission control.
   - Paired with Sticky Epoch-Watermark `SIM` context compaction ([router/context_compaction.py](router/context_compaction.py), `>98%` KV hit rate) and AST-sandboxed execution-verified `-best4`/`-r5` tournament ([router/best_of_n.py](router/best_of_n.py)), all locked by **11/11 unit & property tests** ([tests/test_overlord_invariants.py](tests/test_overlord_invariants.py), [tests/test_router_and_dreaming.py](tests/test_router_and_dreaming.py)).

---

## 5-Way Head-to-Head Engine Matrix (RTX 5090 Laptop 24 GB)

Every engine was benchmarked on the exact same frozen 51-check deterministic suite ([bench/bench_baseline.py](bench/bench_baseline.py)) on the exact same laptop (untouched base weights):

| Engine & Pack | Power | Intel (51) | Code (`T=0`) | JSON (`T=0`) | Prose (`T=0`) | Think (`T=1.0`) | PP 27K / 80K | Vision | Max Ctx (24 GB) | Idle VRAM | Wall |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Basalt Overlord W2 (`83d7602eb`, DFlash2+SAM, C++20)** | **175 W** | **50/51** *(8/8 code)* | **473.5** | **498.3** | **296.9** | **453.8** | **9,709** / 9,319 | 0.37–0.55 s *(0M)* | **512K `int8` / 1M `nvfp4`** *(332K 3/3)* | **20,530 MiB** | **37.2 s** |
| **qwengine v2.1** (`40c0f48d`, CUDA 13.4, `k8v8`, Integral NVFP4) | **175 W** | 49/51 | 326.0 *(889 cached)* | 483.4 | 210.0 | 300.4 | 9,196 / **11,999** | **0.277 s** *(852M)* | `135K` (`--ctx auto` w/ Vis) · FIFO only | 21,684 MiB | 42.0 s |
| **Basalt Wave 1 (`9c51e137b`, BF16 DFlash2)** | **175 W** | 50/51 *(7/8 code)* | 403.1 *(427 4s)* | 436.9 *(451 4s)* | 247.3 | 364.9 | 8,318 / 8,407 | 0.48–0.51 s *(0M)* | 512K `int8` / 1M `nvfp4` | 21,510 MiB | 45.5 s |
| **YASAKANI v0.6.2 P2 `hq24`** (3-bit, DFlash2 `T=0` only) | 95 W | 50/51 | 349.7 | 407.3 | 216.8 | 156.0 *(no draft)* | 943 / 879 | 0.78 s | 512K `rotg4` | 20,974 MiB | — |
| **Strata `UD-IQ4_XS`** (`qwen4-opt`, MTP) | 95 W | 50/51 | 245.3 | 282.6 | 227.7 | 235.2 | 3,839 / 4,229 | 1.10 s | 192K `int8` | 23,194 MiB | — |

**Key empirical takeaways from the `qwengine v2.1` (`2026-12-16` release) head-to-head:**
- **Decode & VRAM:** `basalt-overlord` beats `qwengine v2.1` by **+45.2% on fresh code** (`473.5` vs `326.0`), **+41.4% on prose** (`296.9` vs `210.0`), and **+51.1% on sampled thinking** (`453.8` vs `300.4`), uses **1,154 MiB less standing VRAM**, fits **3.8×–7.7× deeper context** (`512K–1M` vs `135K`), supports **16-slot continuous batching** (vs `qwengine`'s single-stream FIFO) and **strict GBNF JSON** (`50/50` @ `620–668 tok/s`).
- **Where `qwengine v2.1` genuinely wins:** **+28.8% faster 80K cold prefill** (`11,999` vs `9,319 tok/s`, and `13,092 tok/s` at 4K via native FP8 E4M3 MMA attention/dense + CUDA 13.4 PTX `L2::evict_first`), faster standing vision (`0.277 s`), and **`888.9 tok/s`** on `qwengine-bench --coding-chat` when repeated prompts hit its cross-request suffix cache (`589.1 tok/s` pure uncached DFlash2). Note: native Windows build of `qwengine v2.1` required patching an unguarded `<dlfcn.h>` in PR #1 (`src/text/image_processor.cpp`), saved in [patches/qwengine-v21-win32-webp.patch](patches/qwengine-v21-win32-webp.patch).

---

## Config Tier Picker (24 GB VRAM)

| Profile | Config | Launch Script | Context & Slots | Verified Wave-2 Speed (`83d7602eb` @ 175 W) | Best For |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Single-Stream Max Speed (Recommended)** | [configs/basalt_config.json](configs/basalt_config.json) | [launch/launch_basalt.bat](launch/launch_basalt.bat) | **512K `int8`**, `1` slot | **518.3** `basalt-bench` (`686` struct / `309` conv / `275` prose / `327` gram) · **474** code / **498** JSON / **454** think · **10.1K** pp65k · **332K 3/3** | Daily local coding, reasoning, long docs |
| **2. Multi-Agent 4-Slot** | [configs/basalt_config_4slots.json](configs/basalt_config_4slots.json) | [launch/launch_basalt_4slots.bat](launch/launch_basalt_4slots.bat) | **512K `int8`**, `4` slots | Shared 512K elastic KV pool, `100%` VRAM experts | IDE + parallel subagents |
| **3. High-Concurrency 16-Slot SLO** | [configs/basalt_config_16slots.json](configs/basalt_config_16slots.json) | [launch/launch_basalt_16slots.bat](launch/launch_basalt_16slots.bat) | **131K `int8`**, `16` slots | **`c=16` MAX SLO** (`487.6` agg, `1.44s` p95, `34.9` min t/s) · **`501.9` pk** @ `c=64` · **497.0 t/s 30-min soak** (`22.3 GiB`) | Multi-agent swarms / team LAN serving |
| **4. Full 1M Context (`nvfp4` KV)** | [configs/basalt_config_1m.json](configs/basalt_config_1m.json) | [launch/launch_basalt_1m.bat](launch/launch_basalt_1m.bat) | **1M `nvfp4`**, `1` slot | **507.5** `basalt-bench` (`675` struct / `318` conv / `267` prose / `354` gram) · **10,736 eng** pp65k | Whole-repo / 1M context on 24 GB |

---

## Native Windows 11 Build & Setup Recipe

### 1. Prerequisites
- **Visual Studio 2022 Build Tools** (`Desktop development with C++`, MSVC 19.44+, Ninja, CMake)
- **CUDA Toolkit 13.2** (`CUDA\v13.2\bin\x64` on `PATH`) & **NVIDIA Notebook Driver with `NVPCF` (`nvpcf.sys`)** (unlocks full `150–175 W` cTGP on mobile RTX 5090)
- **`uv`** and **Hugging Face CLI (`hf`)**

### 2. Clone, Patch, & Build `basalt-overlord` (`sm_120`) + Zero-GIL C++20 Router
```powershell
git clone https://github.com/jesdga95/basalt.git repos/basalt
cd repos/basalt
git checkout 2d308e504e
git apply ..\..\patches\basalt-overlord-sm120.patch

# Create Python 3.12 runtime venv (required by Basalt server)
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
cd ..\..

# Build native Windows sm_120 release binaries + Zero-GIL C++20 router
.\build_basalt.bat
.\router-cpp\build_router_cpp.bat
```

### 3. Download RadixArk-Calibrated NVFP4 Pack + Attach Q8_0 DFlash2
```powershell
hf download kaushikvira/Qwen4-35B-A3B-nvfp4-basalt --local-dir models\basalt
hf download RadixArk/Qwen4-35B-A3B-Dflash2 --local-dir models\dflash2

# Reversibly attach DFlash2 as Q8_0 (524 MiB on disk; compacted at load to 149 MiB NVFP4/Q8 in VRAM)
.\repos\basalt\.venv\Scripts\python.exe repos\basalt\tools\convert\convert.py `
  --drafter models\dflash2 `
  --into models\basalt\Qwen4-35B-A3B-NVFP4.basalt `
  --undo-dir models\basalt\_undo_dflash2_q8
```

### 4. Launch & Manage (`qwen4` CLI)
```powershell
.\launch\install-cli.ps1            # One-time global `qwen4` shim in %USERPROFILE%\.local\bin

qwen4                               # Foreground: 512K int8 (1-slot) + Zero-GIL C++20 router (:8090)
qwen4 start -bg                     # Background daemon: Basalt (:8091) + C++20 router (:8090)
qwen4 start -Mode 16slots -bg       # 16-slot MAX SLO mode (c=16 @ 1.44s p95, 488-502 tok/s agg)
qwen4 start -Mode 1m -bg            # 1M context (1,048,576 tokens, nvfp4 KV)
qwen4 status                        # Basalt, C++20 router stats, VRAM, clocks, 175 W check
qwen4 bench                         # Run 51-check intelligence + speed suite (~37 s)
qwen4 dream run --tier 2            # Zero-downtime Tier 1+2 Nighttime Dreaming + 175 W canary
qwen4 stop                          # Stop cleanly and verify VRAM freed
```

---

## Silicon Bottleneck Receipt (`nsys --cuda-graph-trace=node`)

Node-level CUDA Graph profiling of full `10,240/10,240` expert decode (`overlord_df2_nodes.sqlite`, `101` graph launches @ `75.9 µs` median, `664` 2D TMA descriptors) identifies the **exact next physical bottlenecks** once DFlash2 overhead was compressed to `0.80–0.94 ms` (`< 9%` of window time):

1. **`hc_fused_kernel` (`164.5 ms`, `14.8%` of GPU time, `4,131` calls @ `20.9 µs`):** Hyper-connection residual stream mixing across all 40 layers — fusing into adjacent RMSNorm/SwiGLU epilogues or migrating to persistent L2 `evict_last` streaming cuts ~10% of total verify latency.
2. **TMA NVFP4 MoE (`gate_up_tma` `147.4 ms` + `down_tma` `98.9 ms` + `combine` `67.6 ms` = `313.9 ms`, `28.3%`):** Bound by `896 GB/s` 256-bit GDDR7 bandwidth and the `175 W` mobile power ceiling (~5.5–6.5 GB active routed experts per `T=8` verify window).
3. **30-Layer GDN Persistent `k_mid` (`140.7 ms`, `12.7%`, `51.0 µs`/layer):** Already lifted via `40 MiB` Persisting L2 pinning (`hitRatio=0.67` over the 60 MiB FP32 GDN state); moving GDN state from FP32 → BF16/FP16 (`30 MiB`) would achieve `100%` (`hitRatio=1.00`) L2 SRAM residency inside the 40 MiB persisting budget.
4. **Cold Prefill FP8 Tensor Core Gap (`9.3K` vs `qwengine v2.1`'s `12.0K` at 80K):** Adopting FP8 E4M3 MMA for prefill QK^T & dense projections + CUDA 13.4 PTX `L2::evict_first` hints is the clearest next ~25–30% prefill leap.

---

## Reproducing All Verification & Torture Gates

```powershell
# 1. Unit & property tests (SIM compaction >98% KV hit, AST sandbox, -best4, C++20 router anti-spoof/413/429)
python -m unittest discover -s tests -v

# 2. 51-check intelligence + speed suite (~37 s)
python bench\bench_baseline.py --name "Basalt Overlord W2" --url http://127.0.0.1:8090 --model qwen4-35b-a3b --out results\my_51check.json

# 3. 332K long-context multi-needle recall gate
python bench\bench_256k_needle.py --url http://127.0.0.1:8090 --target-tokens 250000 --out results\my_needle.json

# 4. Strict 50x GBNF JSON torture, Jagged SLO (c=1..64), 10K Chaos Swarm, and 30-min Thermal Soak
python bench\torture_gates.py --mode json     --url http://127.0.0.1:8090 --count 50 --out results\my_json.json
python bench\torture_gates.py --mode jagged   --url http://127.0.0.1:8090 --levels 1,3,7,13,15,16,17,32,45,64 --out results\my_jagged.json
python bench\torture_gates.py --mode chaos10k --url http://127.0.0.1:8090 --clients 10000 --workers 48 --out results\my_chaos.json
python bench\torture_gates.py --mode soak     --url http://127.0.0.1:8090 --duration 1800 --out results\my_soak.json
```

---

## Repository Layout

```text
├── README.md
├── LICENSE
├── build_basalt.bat                  # Native Windows CUDA 13.2 / SM120 build script
├── patches/
│   ├── basalt-overlord-sm120.patch   # Wave 2 sm_120 patch (compact DFlash2/head, 40MiB L2 GDN, pre-capture, Dual-SAM)
│   └── qwengine-v21-win32-webp.patch # Native Windows PR #1 <dlfcn.h> fix for qwengine v2.1
├── router-cpp/
│   ├── qwen4_router_cpp.cpp          # Native Zero-GIL C++20 96-worker P-core router (anti-spoof, 413, 429, SSE)
│   └── build_router_cpp.bat          # MSVC /O2 build script
├── configs/
│   ├── basalt_config.json            # Recommended: 512K int8, 1 slot, DFlash2, 8 GiB RAM budget
│   ├── basalt_config_4slots.json     # Multi-agent: 512K int8, 4 slots
│   ├── basalt_config_16slots.json    # High-concurrency: 131K int8, 16 slots (c=16 MAX SLO)
│   └── basalt_config_1m.json         # Ultra-long: 1M nvfp4 KV, 1 slot
├── launch/
│   ├── qwen4.ps1 / qwen4.cmd         # Daily-driver CLI (1slot/4slots/16slots/1m + C++20 router + 175W check)
│   ├── install-cli.ps1               # Global `qwen4` shim installer
│   └── launch_basalt*.bat / stop.bat # Direct launchers (BASALT_SAM=1)
├── router/
│   ├── qwen4_router.py               # Python orchestration gateway (d=2 loop, -best4/-r5, SIM compaction)
│   ├── context_compaction.py         # Sticky Epoch-Watermark SIM compactor (>98% KV hit rate)
│   └── best_of_n.py                  # AST-sandboxed execution-verified -best4 / -r5 tournament
├── dreaming/                         # Nighttime Dreaming (Tiers 1–3, 0.0 s downtime)
├── assets/
│   ├── rtx5090-overlord-wave2-card.png  # 2400x1200 (<1 MiB) openllms-card/v2 Retina Card
│   ├── rtx5090_wave2_card.json          # Structured Retina Card data source
│   └── render_overlord_card.py          # Reproducible 2x Retina Playwright renderer
├── bench/
│   ├── bench_baseline.py             # 51-check intelligence + multi-needle + throughput suite
│   ├── tasks_intel.py                # Deterministic code/math/MCQ/IF/tools/vision tasks
│   ├── evolve_sm120.py               # Autonomous NVML kernel/L2/speculation sweep
│   ├── torture_gates.py              # Parity, 50x JSON, Jagged SLO, 10K Chaos, 30-min Soak
│   └── bench_256k_needle.py          # 256K–332K multi-needle recall harness
├── tests/
│   ├── test_overlord_invariants.py   # SIM, AST sandbox, -best4, C++20 router end-to-end tests
│   └── test_router_and_dreaming.py   # Router, d=2 loop, and Dreaming invariant tests
└── results/                          # Raw JSON benchmark, evolution, torture, and soak receipts
```

---

## Notes & Troubleshooting

- **RTX 5090 Laptop Stuck at `95 W` (`ACPI\NVDA0820\NPCF` Code 28 Fix):**
  If `nvidia-smi --query-gpu=enforced.power.limit,power.max_limit --format=csv` reports `95.00 W, 175.00 W`, verify `Get-PnpDevice -InstanceId "ACPI\NVDA0820\NPCF"` and install `NVPCF\nvpcf.inf` from the matching official Notebook WHQL driver (`pnputil /add-driver .\nvpcf\NVPCF\nvpcf.inf /install`) — unlocks `175 W` and `14,301 MHz` GDDR7 immediately without reinstalling the display driver or rebooting.
