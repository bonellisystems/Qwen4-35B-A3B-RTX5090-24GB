# Qwen4-35B-A3B on RTX 5090 Laptop (24 GB VRAM) — Basalt NVFP4 + DFlash2

![NVIDIA RTX 5090 Laptop 24 GB — Qwen4-35B-A3B Hero Infographic](assets/rtx5090-basalt-hero.png)

Reproducible native Windows 11 recipe, configs, launchers, opt-in recurrent verification looping (`d=2`), Nighttime Dreaming (Tiers 1–3), and intelligence + throughput benchmarks for running **[Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B)** with **all 10,240/10,240 MoE experts resident in 24 GB VRAM**, **512K `int8` or 1M `nvfp4` elastic KV context**, **lossless RadixArk DFlash2 block drafting**, **dynamic GPU vision**, and **OpenAI + Anthropic APIs** on a single **NVIDIA GeForce RTX 5090 Laptop GPU (24 GB, Blackwell `sm_120`, 175 W)**.

> **Tested hardware:** Lenovo Legion Pro 7 16IAX10H (`83F5`), RTX 5090 Laptop GPU (`24,463 MiB` VRAM, `sm_120`, 82 SMs, `150 W` cTGP + `25 W` Dynamic Boost = `175 W`, `14,301 MHz` GDDR7, driver `616.92` + `nvpcf.sys`, CUDA `13.2.78`), 64 GB DDR5, NVMe SSD, Windows 11 native.

---

## Headline Results (Basalt `main` `9c51e137b` + RadixArk NVFP4 + DFlash2 @ 175 W)

- **Official `basalt-bench` (`lossy: []`, 175 W):**
  - **512K `int8` (`auto:32768`, 8 GiB RAM budget):** **435.8 tok/s token-weighted decode** (**591.5** struct / **246.1** conv / **224.4** prose) · **7,840 tok/s** 16K prefill · **8,585 tok/s** 64K prefill · **15 s** cold start
  - **1M `nvfp4` KV (`1,048,576` ctx):** **450.8 tok/s token-weighted decode** (**594.3** struct / **238.6** conv / **220.9** prose) · **6,020 tok/s** 16K prefill · **6,374 tok/s** 64K prefill
  - **+32% to +36% faster** token-weighted decode (and **+65% faster** structured output) than the published 175 W RTX 5090 Laptop community row (`330.3 tok/s`, `basalt#1301`)
- **51-Check Suite (lossless DFlash2, 512K `int8`, 175 W):** **403–427 tok/s** code · **437–451 tok/s** JSON · **357–365 tok/s** sampled thinking (`temp=1.0`) · **239–247 tok/s** prose · **8,327 tok/s** 27K prefill · **8,496 tok/s** 80K prefill · **45.5 s** full suite wall time
- **Long-context recall (196,008 tokens on 24 GB @ 175 W):** **3/3 exact needles** · **7,834 tok/s** prefill (`25.2 s` TTFT) · **256.3 tok/s** decode at 196K depth · `23,544 / 24,463 MiB` VRAM
- **Dynamic GPU Vision:** **0.48–0.51 s** (borrows expert slots only during image encode; `0 MiB` standing VRAM)
- **Intelligence Gate (51 programmatic checks, zero LLM judge):** **51/51 (100.0%)** via opt-in **`d=2` Recurrent Verification Looping** (`qwen4-35b-a3b-loop`, `70.9 s` full suite, lifting code `7/8 -> 8/8`; **50/51 (98.04%)** at zero-overhead `d=1` on both 1-slot and 4-slot 512K `int8`: `10/10` math, `12/12` STEM/CS MCQ, `8/8` strict IF, `6/6` OpenAI tools & abstention, `1/1` vision, `6/6` multi-needle)
- **Nighttime Dreaming (Tiers 1 + 2 + 3, 0.0 s downtime):** Live verified **6/6** hot-prefix KV pre-warming (`1.12 s`), **622.2 tok/s** DFlash2 structured JSON canary + **175 W NVPCF** thermal/power audit (`0.76 s`), atomic router hint hot-reload, and opt-in Tier 3 51-check-gated promotion with rollback
- **VRAM & Host RAM footprint:** `21,510 MiB` VRAM idle (`10,240/10,240` experts 100% VRAM-resident, zero-doorbell CUDA graphs with 209 PDL launches), `22,488 MiB` peak at 80K; only `~8 GiB` pinned host RAM (`resident-budget-gib: 8`)

---

## Config Tier Picker (24 GB VRAM)

| Profile | Config | Launch Script | Context & Slots | Verified Speed (`9c51e137b` @ 175 W) | Best For |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Single-Stream Max Speed (Recommended)** | [configs/basalt_config.json](configs/basalt_config.json) | [launch/launch_basalt.bat](launch/launch_basalt.bat) | **512K `int8`**, `1` slot | **50/51** · `403` code / `437` JSON / `365` think / `247` prose · `8.3K / 8.4K` pp (`435.8` `basalt-bench`) | Daily local coding, reasoning, long docs |
| **2. Multi-Agent / Concurrent** | [configs/basalt_config_4slots.json](configs/basalt_config_4slots.json) | [launch/launch_basalt_4slots.bat](launch/launch_basalt_4slots.bat) | **512K `int8`**, `4` slots | **50/51** · `427` code / `451` JSON / `357` think / `239` prose · `8.3K / 8.5K` pp | Parallel subagents / IDE + chat sharing one KV pool |
| **3. Full 1M Context (`nvfp4` KV)** | [configs/basalt_config_1m.json](configs/basalt_config_1m.json) | [launch/launch_basalt_1m.bat](launch/launch_basalt_1m.bat) | **1M `nvfp4`**, `1` slot | **49/51** *(95 W gate)* · `594` struct / `239` conv / `221` prose · `6.0K / 6.4K` pp (`450.8` `basalt-bench` @ 175 W) | Whole-repo / ultra-long document sessions on 24 GB |

**Why `ple-io: direct` + `ple-row-cache: 4194304` + `resident-budget-gib: 8`?**
- Qwen4-35B-A3B carries a `20.3 GiB` Layer-2 PLE n-gram table (`Q8_0`), and Basalt's unbounded `--resident-experts` pins `17.55 GiB` of host RAM for expert refills even when all `10,240/10,240` experts live in VRAM.
- Capping `--resident-budget-gib 8` + `ple-io: direct` + `ple-row-cache: 4194304` (`~370 MB` hot n-gram cache) + `prefill: auto:32768` cuts pinned host RAM by **~12 GiB**, speeds cold start from `19 s` to `14–15 s`, keeps dynamic vision (`3.53 GiB` borrow) and hot prefill refills 100% RAM-backed (`8.5K tok/s` prefill, `0.48 s` vision), and prevents host OOMs during heavy Windows multitasking.

---

## Why Basalt NVFP4? (4-Way Engine Baseline)

All four contenders were first benchmarked head-to-head on the exact same frozen 51-check intelligence + speed suite ([bench/bench_baseline.py](bench/bench_baseline.py)) at the same `~94 W` baseline power envelope before optimizing Basalt and unlocking 175 W:

| Engine & Pack | Power | Intel (51) | Code (`T=0`) | JSON (`T=0`) | Prose (`T=0`) | Think (`T=1.0`) | PP 27K / 80K | Vision | Context | VRAM (MiB) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Basalt NVFP4 (baseline `f6f13ab`, MTP)** | 95 W | **51/51** | 193.3 | 207.2 | 166.4 | 192.5 | 6,784 / 6,414 | 0.58 s | 256K `int8` | **20,518–21,846** |
| **Strata `UD-IQ4_XS` (`qwen4-opt`, MTP)** | 95 W | 50/51 | 245.3 | 282.6 | 227.7 | 235.2 | 3,839 / 4,229 | 1.10 s | 192K `int8` | 23,194–23,254 |
| **YASAKANI v0.6.2 P2 `hq24` (DFlash2 Q8)** | 95 W | 50/51 | 349.7 | 407.3 | 216.8 | 156.0 *(no draft)* | 943 / 879 | 0.78 s | 512K `rotg4` | 20,974–21,580 |
| **YASAKANI v0.6.2 P1 `max32` (DFlash2 Q8)** | 95 W | 49/51 | 341.2 | 323.0 | 164.7 | 110.4 *(no draft)* | 767 / 715 | 1.69 s | 512K `rotg4` | 22,444–23,048 |
| **Basalt NVFP4 Tuned (`9c51e137b` + DFlash2)** | 95 W | **50/51** | 340.8 | 358.8 | 218.6 | 321.9 | 7,181 / 6,938 | 0.54 s | 512K `int8` | 21,510–22,488 |
| **Basalt NVFP4 Tuned (`9c51e137b` + DFlash2)** | **175 W** | **50/51** | **403.1** *(426.6 4s)* | **436.9** *(451.3 4s)* | **247.3** | **364.9** | **8,318 / 8,407** | **0.51 s** *(0.48 s 4s)* | **512K `int8`** | **21,510–22,488** |

Key takeaways:
1. **Basalt NVFP4 + DFlash2** combines **~9x faster long-context prefill** (`8.3–8.5K tok/s` vs YASAKANI `0.88–0.94K tok/s`), **>2.3x faster sampled thinking decode** (`364.9 tok/s` vs YASAKANI `156.0 tok/s`, because YASAKANI v0.6.2 disables DFlash2 whenever `temperature > 0`), fastest dynamic GPU vision (`0.48–0.51 s`), 512K `int8` / 1M `nvfp4` elastic context, and RadixArk-calibrated NVFP4 weights (`KLD 0.0196`, `95.69%` top-1 vs BF16).
2. Raw JSON files for every engine baseline and optimization run are preserved in [`results/`](results/).

---

## Optimization Progression (Verified Step-by-Step)

Every single change was isolated and re-benchmarked on the same 51-check intelligence + speed suite:

| Step / Experiment | Power | Intel | Code | JSON | Prose | Think (`T=1.0`) | PP 27K / 80K | Vision | Wall | Result File |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Baseline** (`f6f13ab`, MTP, 256K, `direct`) | 95 W | 51/51 | 193.3 | 207.2 | 166.4 | 192.5 | 6,784 / 6,414 | 0.58 s | 82.3 s | [baseline_basalt_nvfp4.json](results/baseline_basalt_nvfp4.json) |
| **Exp 1** (`86f29b427` SM120 kernels, MTP, 256K) | 95 W | 50/51 | 213.1 | 231.9 | 171.1 | 200.4 | 7,084 / 6,681 | 0.60 s | 84.5 s | [opt1_basalt_main_mtp_direct.json](results/opt1_basalt_main_mtp_direct.json) |
| **Exp 2** (`86f29b427` + **RadixArk DFlash2**, 256K) | 95 W | 50/51 | 300.3 | 305.4 | 196.3 | 275.4 | 7,182 / 6,893 | 0.49 s | 68.9 s | [opt2_basalt_main_dflash2_direct.json](results/opt2_basalt_main_dflash2_direct.json) |
| **Exp 3** (`+ ple-io ram, mmap-experts`, 256K) | 95 W | 50/51 | 317.0 | 353.4 | 182.4 | 255.3 | 4,616 / 6,555 | 1.20 s | 70.1 s | [opt3_basalt_main_dflash2_ram.json](results/opt3_basalt_main_dflash2_ram.json) |
| **Exp 5** (`86f29b427`, 512K `int8`, 1 slot, `16M` cache) | 95 W | 50/51 | 323.2 | 342.8 | 216.3 | 302.6 | 7,132 / 6,900 | 0.49 s | 55.8 s | [opt5_basalt_main_dflash2_512k_1slot.json](results/opt5_basalt_main_dflash2_512k_1slot.json) |
| **Exp 7** (`9c51e137b`, 512K `int8`, 1 slot, `8G` RAM, `auto:32768`) | 95 W | 50/51 | 340.8 | 358.8 | 218.6 | 321.9 | 7,181 / 6,938 | 0.54 s | 52.2 s | [opt7_basalt_9c51e13_512k_1slot.json](results/opt7_basalt_9c51e13_512k_1slot.json) |
| **Exp 8** (`9c51e137b`, 512K `int8`, 4 slots, `#849` fixed) | 95 W | 50/51 | 324.6 | 348.1 | 199.8 | 275.0 | 7,101 / 6,996 | 0.54 s | 54.5 s | [opt8_basalt_9c51e13_512k_4slots.json](results/opt8_basalt_9c51e13_512k_4slots.json) |
| **Exp 9** (`9c51e137b`, 1M `nvfp4` KV, 1 slot) | 95 W | 49/51 | 325.7 | 357.5 | 218.0 | 310.8 | 5,205 / 5,045 | 0.52 s | 57.2 s | [opt9_basalt_9c51e13_1m_nvfp4.json](results/opt9_basalt_9c51e13_1m_nvfp4.json) |
| **Exp 10 (Peak 1-Slot)** (`9c51e137b` + **NVPCF 175 W**, 512K `int8`) | **175 W** | **50/51** | 403.1 | 436.9 | **247.3** | **364.9** | 8,318 / 8,407 | 0.51 s | **45.5 s** | [opt10_basalt_9c51e13_175w_512k_1slot.json](results/opt10_basalt_9c51e13_175w_512k_1slot.json) |
| **Exp 11 (Peak 4-Slot)** (`9c51e137b` + **NVPCF 175 W**, 512K `int8`) | **175 W** | **50/51** | **426.6** | **451.3** | 239.1 | 356.6 | **8,327 / 8,496** | **0.48 s** | 47.2 s | [opt11_basalt_9c51e13_175w_512k_4slots.json](results/opt11_basalt_9c51e13_175w_512k_4slots.json) |
| **Exp 12 (Opt-In `d=2` Loop)** (`9c51e137b` + **175 W** + `qwen4_router.py`) | **175 W** | **51/51 (100%)** | *596.7 P2* | *636.7 P2* | *594.9 P2* | *372.0 P2* | 7,662 / 8,012 | 0.50 s | 70.9 s | [opt12_basalt_9c51e13_175w_512k_loop_d2.json](results/opt12_basalt_9c51e13_175w_512k_loop_d2.json) |

### Official `basalt-bench` Comparison (RTX 5090 Laptop 24 GB)

| Setup | Power | Token-Weighted Decode | `tg conv` | `tg struct` | `tg prose` | `pp16384` | `pp65536` | Result File |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| Basalt community row (`PR #1301`, `da89c7cab4`, MTP, WSL2) | 175 W | 330.3 | 269.0 | 357.6 | 256.4 | 6,496 | 7,621 | upstream `#1301` |
| This recipe (`9c51e137b`, DFlash2, 512K `int8`, pre-NVPCF) | 95 W | 374.6 | 225.3 | 489.2 | 202.8 | 6,730 | 7,078 | [sweep_9c51e13_auto_32768.json](results/sweep_9c51e13_auto_32768.json) |
| **This recipe (`9c51e137b`, DFlash2, 512K `int8`, + NVPCF)** | **175 W** | **435.8** | **246.1** | **591.5** | **224.4** | **7,840** | **8,585** | [basalt_bench_5090_175w_9c51e13.json](results/basalt_bench_5090_175w_9c51e13.json) |
| **This recipe (`9c51e137b`, DFlash2, 1M `nvfp4` KV, + NVPCF)** | **175 W** | **450.8** | 238.6 | **594.3** | 220.9 | 6,020 | 6,374 | [basalt_bench_5090_175w_1m_nvfp4.json](results/basalt_bench_5090_175w_1m_nvfp4.json) |

Additional 196K multi-needle validations (`3/3` exact needles at 15% / 50% / 85% depth):
- **95 W:** [opt5_basalt_200k_needle.json](results/opt5_basalt_200k_needle.json) — `196,006` tokens, `6,547.8 tok/s` prefill (`30.4 s`), `240.2 tok/s` decode, `23,540 MiB` VRAM, `100.0%` expert cache hit (`0.0%` PCIe).
- **175 W:** [opt10_basalt_175w_200k_needle.json](results/opt10_basalt_175w_200k_needle.json) — `196,008` tokens, **`7,833.5 tok/s` prefill (`25.2 s`)**, **`256.3 tok/s` decode**, `23,544 MiB` VRAM.

---

## Native Windows 11 Build & Setup Recipe

### 1. Prerequisites
- **Visual Studio 2022 Build Tools** (`Desktop development with C++`, MSVC 19.44+, Ninja, CMake)
- **CUDA Toolkit 13.2** (compatible with NVIDIA driver `616.92` / CUDA UMD `13.4`; CUDA 13.2 places runtime DLLs in `CUDA\v13.2\bin\x64`, which the launcher scripts prepend to `PATH`)
- **NVIDIA Notebook Driver with `NVPCF` (`NVIDIA Platform Controllers and Framework`) installed** — required on RTX 5090 Laptops to unlock full `150–175 W` cTGP (see [Troubleshooting](#notes--troubleshooting) if `enforced.power.limit` is stuck at `95 W`)
- **`uv`** and **Hugging Face CLI (`hf`)**

### 2. Clone & Build Basalt (`sm_120`, `qwen4exp`)
```powershell
git clone https://github.com/jesdga95/basalt.git repos/basalt
cd repos/basalt
git checkout 9c51e137b   # or latest main

# Create Python 3.12 runtime venv (required by Basalt server)
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
cd ..\..

# Build native Windows sm_120 release binaries (pass --incremental for fast rebuilds after git pull)
.\build_basalt.bat
```

### 3. Download RadixArk-Calibrated NVFP4 Pack + Attach DFlash2
Download the pre-converted RadixArk-calibrated Basalt NVFP4 pack (~42.2 GiB) and RadixArk's DFlash2 drafter (~0.8 GiB):
```powershell
hf download kaushikvira/Qwen4-35B-A3B-nvfp4-basalt --local-dir models\basalt
hf download RadixArk/Qwen4-35B-A3B-Dflash2 --local-dir models\dflash2

# Attach DFlash2 reversibly into the .basalt pack (appends 1 section; _undo_dflash2 enables bit-exact --roll-back)
.\repos\basalt\.venv\Scripts\python.exe repos\basalt\tools\convert\convert.py `
  --drafter models\dflash2 `
  --into models\basalt\Qwen4-35B-A3B-NVFP4.basalt `
  --undo-dir models\basalt\_undo_dflash2
```
*(Alternatively, download [jesdga/Qwen4-35B-A3B-Basalt](https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt), which ships DFlash2 pre-attached from Qwen's BF16 checkpoint, or convert [RadixArk/Qwen4-35B-A3B-NVFP4](https://huggingface.co/RadixArk/Qwen4-35B-A3B-NVFP4) directly via `repos/basalt/tools/convert/convert.py`.)*

### 4. Launch the Server

#### Recommended: Global `qwen4` CLI
Install the global `qwen4` command shim once into `%USERPROFILE%\.local\bin` (or run `.\launch\qwen4.cmd` directly):
```powershell
.\launch\install-cli.ps1
```
Then launch and manage Qwen4 from any terminal:
```powershell
qwen4                          # Foreground: 512K int8, 1 slot + d=2 loop gateway (:8090)
qwen4 start -bg                # Background daemon: Basalt (:8091) + Loop/Dream gateway (:8090)
qwen4 start -Mode 4slots -bg   # Multi-agent: 512K int8, 4 concurrent slots
qwen4 start -Mode 1m           # Full 1M context (1,048,576 tokens, nvfp4 KV)
qwen4 start -bg -Open          # Start in background and open live web UI

qwen4 status                   # Basalt, Loop gateway stats, VRAM, clocks, 175W power check
qwen4 ui                       # Open http://127.0.0.1:8091/ in browser
qwen4 logs                     # Tail background server log
qwen4 bench                    # Run 51-check intelligence + speed suite (d=1, ~45 s)
qwen4 bench -Loop              # Run 51-check intelligence + speed suite via d=2 loop (~71 s)
qwen4 dream status             # Inspect Nighttime Dreaming status (Tiers 1+2+3)
qwen4 dream run --tier 2       # Run zero-downtime Tier 1+2 Dreaming + 175W NVPCF canary
qwen4 dream install-schedule   # Register daily 02:30 Windows Task Scheduler job
qwen4 stop                     # Stop Basalt + router cleanly and verify VRAM freed
```

#### Direct Batch Launchers
```powershell
.\launch\launch_basalt.bat          # 512K int8, 1 slot
.\launch\launch_basalt_4slots.bat   # 512K int8, 4 concurrent slots
.\launch\launch_basalt_1m.bat       # 1M nvfp4 KV, 1 slot
.\launch\stop.bat                   # Stop all local servers
```
- **Basalt Direct OpenAI API:** `http://127.0.0.1:8091/v1` (model alias `qwen4-35b-a3b`)
- **Looping & Dreaming Gateway:** `http://127.0.0.1:8090/v1` (`d=1`: `qwen4-35b-a3b`, opt-in `d=2`: `qwen4-35b-a3b-loop`)
- **Anthropic API (Claude Code):** `http://127.0.0.1:8091/v1/messages` (or `http://127.0.0.1:8090/v1/messages`)
- **Live Stats UI:** `http://127.0.0.1:8091/`

---

## Opt-In Recurrent Verification Looping (`d=2`) & Nighttime Dreaming (Tiers 1–3)

### Opt-In Recurrent Verification Looping (`router/qwen4_router.py`)
`qwen4 start` launches a lightweight pure-Python gateway on `http://127.0.0.1:8090` in front of Basalt (`:8091`):
- **`qwen4-35b-a3b` (`d=1`, default):** Zero-overhead unbuffered streaming & non-streaming passthrough (OpenAI + Anthropic `/v1/messages`) with trace recording for Nighttime Dreaming.
- **`qwen4-35b-a3b-loop` (`d=2`, opt-in, or `"loop_depth": 2` / header `X-Qwen4-Loop-Depth: 2`):**
  1. Runs Pass 1 at full DFlash2 speed (~403–451 tok/s), automatically short-circuiting tool calls, multimodal vision, and `>24K`-char needle prompts (where Pass 1 already scores `100%`).
  2. Runs a **KV-cache-hot Pass 2** self-verification & refinement pass on the exact same Basalt checkpoint pool (zero prompt re-prefill, streaming live at **`510.9 tok/s`** on a 512-token Dijkstra benchmark vs `327.7 tok/s` `d=1`, `2.86 s` vs `1.69 s` wall) — lifting the 51-check programmatic suite from **`50/51` → `51/51 (100.0%)`** (`8/8` code, `10` revisions across `53` requests, `70.9 s` total wall; raw logs in [opt12_basalt_9c51e13_175w_512k_loop_d2.json](results/opt12_basalt_9c51e13_175w_512k_loop_d2.json) and [opt12_loop_dream_verify.json](results/opt12_loop_dream_verify.json)).

### Nighttime Dreaming (`dreaming/qwen4_dream.py`)
| Tier | Mode | Downtime | Verified RTX 5090 Behavior |
|---:|---|---:|---|
| **Tier 1** | Episodic Memory + KV Pre-Warm | **0.0 s** | Consolidates daily traces (`52` scanned → `episodes.jsonl` + `hot_prefixes.json`) and pre-warms **`6/6`** hot prefixes into Basalt's KV checkpoint pool (`1.12 s`). |
| **Tier 2** | **Default** (Calibration + Canary) | **0.0 s** | Atomically updates router hints (`POST /v1/dream/reload`), runs a live structured JSON DFlash2 speed canary (**`622.2 tok/s`**), and audits RTX 5090 **175 W `NVPCF`** (`enforced.power.limit >= 150 W`, `72 °C`, `0.76 s`). |
| **Tier 3** | **Opt-In** (`--accept-downtime-window`) | Gated | Strictly requires explicit opt-in and passes the live **51-check intelligence gate** (`>= 50/51`, `100%` tools/vision/multi-needle) before atomic candidate promotion, with instant `qwen4 dream rollback`. |

Run `python -m unittest discover -s tests -v` to verify all 6 router, looping, and dreaming invariant tests.

---

## Reproducing the Benchmarks

### 51-Check Intelligence + Speed Baseline (~45 s @ 175 W)
```powershell
.\repos\basalt\.venv\Scripts\python.exe bench\bench_baseline.py `
  --name "Basalt NVFP4 + DFlash2 (175W, 512K int8)" `
  --url "http://127.0.0.1:8091" `
  --model "qwen4-35b-a3b" `
  --out "results\my_run.json"
```

### Official `basalt-bench` Standardized Suite
```powershell
$env:PATH = "C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin\x64;$env:PATH"
.\repos\basalt\bin\basalt-bench.exe `
  --model models\basalt\Qwen4-35B-A3B-NVFP4.basalt `
  -p 16384,65536 -t conv,struct,prose --power-label 175W -o json `
  -- --drafter dflash2 --kv int8 --max-context 524288 --ple-io direct --ple-row-cache 4194304 --resident-experts --resident-budget-gib 8 --prefill auto:32768
```

---

## Repository Layout

```text
├── README.md
├── LICENSE
├── build_basalt.bat                  # Native Windows CUDA 13.2 / SM120 build script (--incremental supported)
├── configs/
│   ├── basalt_config.json            # Recommended: 512K int8, 1 slot, DFlash2, 8 GiB RAM budget, auto:32768
│   ├── basalt_config_4slots.json     # Multi-agent: 512K int8, 4 concurrent slots
│   └── basalt_config_1m.json         # Ultra-long: 1M nvfp4 KV, 1 slot
├── launch/
│   ├── qwen4.ps1                     # Daily-driver CLI (start/stop/status/ui/logs/bench + 175W check)
│   ├── qwen4.cmd                     # Windows CMD/PowerShell wrapper for qwen4.ps1
│   ├── install-cli.ps1               # Installs global `qwen4` shim into %USERPROFILE%\.local\bin
│   ├── launch_basalt.bat             # Start single-stream 512K server (port 8091)
│   ├── launch_basalt_4slots.bat      # Start 4-slot 512K server (port 8091)
│   ├── launch_basalt_1m.bat          # Start 1M nvfp4 server (port 8091)
│   └── stop.bat                      # Stop local servers cleanly
├── assets/
│   ├── rtx5090-basalt-hero.png       # 2400x1350 RTX 5090 hero infographic
│   ├── rtx5090-basalt-hero.html      # Reproducible HTML/SVG source for hero visual
│   └── render_hero.py                # Playwright 2x retina PNG renderer
├── router/
│   └── qwen4_router.py               # Prefix-aware gateway (:8090) + opt-in d=2 looping + Dreaming reload
├── dreaming/
│   ├── qwen4_dream.py                # Unified Nighttime Dreaming CLI (status/run/rollback/install-schedule)
│   ├── tier1_memory.py               # Tier 1: Episodic memory consolidation + KV prefix pre-warming (0.0s)
│   ├── tier2_drafter.py              # Tier 2: Hint reload + live DFlash2 canary + 175W NVPCF audit (0.0s)
│   ├── tier3_lora.py                 # Tier 3: Opt-in 51-check-gated promotion + rollback
│   └── dreaming.toml.example         # Default Nighttime Dreaming config template
├── tests/
│   └── test_router_and_dreaming.py   # Unit & invariant tests for router, d=2 looping, and dreaming tiers
├── bench/
│   ├── bench_baseline.py             # 51-check intelligence + multi-needle + throughput runner
│   ├── tasks_intel.py                # Deterministic code/math/MCQ/IF/tools/vision checks
│   └── bench_head_to_head.py         # Extended multi-depth speed & needle comparison script
└── results/                          # Raw JSON benchmark logs for all baselines and tuning runs
```

*(Comparison configs/launchers for Strata and YASAKANI from the initial 3-engine evaluation remain in `configs/` and `launch/` for reproducibility.)*

---

## Notes & Troubleshooting

- **RTX 5090 Laptop Stuck at `95 W` (`ACPI\NVDA0820\NPCF` Code 28 Fix):**
  If `nvidia-smi --query-gpu=enforced.power.limit,power.max_limit --format=csv` reports `95.00 W, 175.00 W` even in Performance / Custom `150 W + 25 W` mode, check whether `NVIDIA Platform Controllers and Framework` (`nvpcf.sys`) is missing:
  ```powershell
  Get-PnpDevice -InstanceId "ACPI\NVDA0820\NPCF" | Select-Object Status, FriendlyName
  ```
  If it reports `Error` (Code 28 — common after NVCleanstall or stripped OEM installs), extract **only** the `NVPCF` folder from the matching official NVIDIA Notebook WHQL `.exe` (`tar -xf <driver>.exe -C nvpcf_dir NVPCF`) and install it from an elevated prompt without touching your display driver or rebooting:
  ```powershell
  pnputil /add-driver .\nvpcf_dir\NVPCF\nvpcf.inf /install
  ```
  On our Lenovo Legion Pro 7 16IAX10H (`616.92`), this immediately raised `enforced.power.limit` from `95 W` to `175 W` and GDDR7 clocks from `9,001–11,301 MHz` to `14,301 MHz`, boosting code/JSON decode by **+25%** (`341 -> 427` tok/s) and structured output from `489 -> 592` tok/s.
- **CUDA 13.2 DLL path:** If `basalt.exe` fails to start with a missing `cudart64_13.dll` or `cublas64_13.dll`, ensure `C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin\x64` is on `PATH` (handled automatically by the launcher scripts).
- **Optional `--relaxed-drafting 0.5`:** All numbers in this repo use **exact lossless** verification (`lossy: []`). Passing `--relaxed-drafting 0.5` accelerates sampled (`temperature > 0`) decoding further while keeping greedy output bitwise identical, at the cost of relaxing exact sampling distribution fidelity.

## License

Recipe scripts, configs, and benchmark harness are released under the [Apache-2.0 License](LICENSE). Model weights are governed by [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) and [RadixArk/Qwen4-35B-A3B-Dflash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2) (Apache-2.0).
