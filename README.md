# Qwen4-35B-A3B on RTX 5090 Laptop (24 GB VRAM) — Basalt NVFP4 + DFlash2

Reproducible native Windows 11 recipe, configs, launchers, and intelligence + throughput benchmarks for running **[Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B)** with **all 10,240/10,240 MoE experts resident in 24 GB VRAM**, **512K `int8` or 1M `nvfp4` elastic KV context**, **lossless RadixArk DFlash2 block drafting**, **dynamic GPU vision**, and **OpenAI + Anthropic APIs** on a single **NVIDIA GeForce RTX 5090 Laptop GPU (24 GB, Blackwell `sm_120`)**.

> **Tested hardware & power envelope:** RTX 5090 Laptop GPU (`24,463 MiB` VRAM, `sm_120`, 82 SMs, driver `616.92`, CUDA `13.2.78`), 64 GB DDR5, NVMe SSD, Windows 11 native. All measurements below were recorded while Lenovo's EC enforced `95 W` GPU cTGP (`9,001–11,301 MHz` GDDR7 vs `175 W` / `14,001 MHz` max — see [Troubleshooting](#notes--troubleshooting) for unlocking full 175 W cTGP).

---

## Headline Results (Basalt `main` `9c51e137b` + RadixArk NVFP4 + DFlash2 @ ~95 W)

- **51-Check Decode (lossless DFlash2, 512K `int8`, 1 slot):** **340.8 tok/s** code · **358.8 tok/s** JSON · **321.9 tok/s** sampled thinking (`temp=1.0`) · **218.6 tok/s** prose · **52.2 s** full suite wall time
- **Official `basalt-bench` (`lossy: []`, 512K `int8`, `auto:32768`, 8 GiB RAM budget):** **374.55 tok/s token-weighted decode** (**489.2** struct / **225.3** conv / **202.8** prose) · **6,730 tok/s** 16K prefill · **7,078 tok/s** 64K prefill · **14 s** cold start — ahead of the published 175 W RTX 5090 Laptop community row (`330.3 tok/s`, `basalt#1301`) even at 95 W
- **Long-context recall (196,006 tokens on 24 GB):** **3/3 exact needles** · **6,548 tok/s** prefill (`30.4 s` TTFT) · **240.2 tok/s** decode at 196K depth · `100.0%` expert cache hit (`0.0%` PCIe) · `23,540 / 24,463 MiB` VRAM
- **Dynamic GPU Vision:** **0.49–0.54 s** (borrows expert slots only during image encode; `0 MiB` standing VRAM)
- **Intelligence Gate (51 programmatic checks, zero LLM judge):** **51/51 (100.0%)** baseline / **50/51 (98.04%)** on both 1-slot and 4-slot 512K `int8` (`10/10` math, `12/12` STEM/CS MCQ, `8/8` strict IF, `6/6` OpenAI tools & abstention, `1/1` vision, `6/6` multi-needle)
- **VRAM & Host RAM footprint:** `21,510 MiB` VRAM idle (`10,240/10,240` experts 100% VRAM-resident, zero-doorbell CUDA graphs with 209 PDL launches), `22,488 MiB` peak at 80K; only `~8 GiB` pinned host RAM (`resident-budget-gib: 8`)

---

## Config Tier Picker (24 GB VRAM)

| Profile | Config | Launch Script | Context & Slots | Verified Speed (`9c51e137b` @ ~95 W) | Best For |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Single-Stream Max Speed (Recommended)** | [configs/basalt_config.json](configs/basalt_config.json) | [launch/launch_basalt.bat](launch/launch_basalt.bat) | **512K `int8`**, `1` slot | **50/51** · `341` code / `359` JSON / `322` think / `219` prose · `7.2K / 6.9K` pp | Daily local coding, reasoning, long docs |
| **2. Multi-Agent / Concurrent** | [configs/basalt_config_4slots.json](configs/basalt_config_4slots.json) | [launch/launch_basalt_4slots.bat](launch/launch_basalt_4slots.bat) | **512K `int8`**, `4` slots | **50/51** · `325` code / `348` JSON / `275` think / `200` prose · `7.1K / 7.0K` pp | Parallel subagents / IDE + chat sharing one KV pool |
| **3. Full 1M Context (`nvfp4` KV)** | [configs/basalt_config_1m.json](configs/basalt_config_1m.json) | [launch/launch_basalt_1m.bat](launch/launch_basalt_1m.bat) | **1M `nvfp4`**, `1` slot | **49/51** · `326` code / `358` JSON / `311` think / `218` prose · `5.2K / 5.0K` pp | Whole-repo / ultra-long document sessions on 24 GB |

**Why `ple-io: direct` + `ple-row-cache: 4194304` + `resident-budget-gib: 8`?**
- Qwen4-35B-A3B carries a `20.3 GiB` Layer-2 PLE n-gram table (`Q8_0`), and Basalt's unbounded `--resident-experts` pins `17.55 GiB` of host RAM for expert refills even when all `10,240/10,240` experts live in VRAM.
- Capping `--resident-budget-gib 8` + `ple-io: direct` + `ple-row-cache: 4194304` (`~370 MB` hot n-gram cache) + `prefill: auto:32768` cuts pinned host RAM by **~12 GiB**, speeds cold start from `19 s` to `14 s`, keeps dynamic vision (`3.53 GiB` borrow) and hot prefill refills 100% RAM-backed (`7.1K tok/s` prefill, `0.54 s` vision), and prevents host OOMs during heavy Windows multitasking.

---

## Why Basalt NVFP4? (4-Way Engine Baseline)

All contenders were benchmarked on the exact same frozen 51-check intelligence + speed suite ([bench/bench_baseline.py](bench/bench_baseline.py)) on this RTX 5090 Laptop 24 GB (~94–95 W):

| Engine & Pack | Intel (51) | Code (`T=0`) | JSON (`T=0`) | Prose (`T=0`) | Think (`T=1.0`) | PP 27K / 80K | Vision | Context | VRAM (MiB) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Basalt NVFP4 (baseline `f6f13ab`, MTP)** | **51/51** | 193.3 | 207.2 | 166.4 | 192.5 | 6,784 / 6,414 | 0.58 s | 256K `int8` | **20,518–21,846** |
| **Strata `UD-IQ4_XS` (`qwen4-opt`, MTP)** | 50/51 | 245.3 | 282.6 | **227.7** | 235.2 | 3,839 / 4,229 | 1.10 s | 192K `int8` | 23,194–23,254 |
| **YASAKANI v0.6.2 P2 `hq24` (DFlash2 Q8)** | 50/51 | **349.7** | **407.3** | 216.8 | 156.0 *(no draft)* | 943 / 879 | 0.78 s | 512K `rotg4` | 20,974–21,580 |
| **YASAKANI v0.6.2 P1 `max32` (DFlash2 Q8)** | 49/51 | 341.2 | 323.0 | 164.7 | 110.4 *(no draft)* | 767 / 715 | 1.69 s | 512K `rotg4` | 22,444–23,048 |
| **Basalt NVFP4 Tuned (`9c51e137b` + DFlash2)** | **50/51** | **340.8** | **358.8** | **218.6** | **321.9** | **7,181 / 6,938** | **0.54 s** | **512K `int8`** | **21,510–22,488** |

Key takeaways:
1. **Basalt NVFP4 + DFlash2 (`9c51e137b`)** delivers **7.5–8x faster long-context prefill** (`6.9–7.2K tok/s` vs YASAKANI `0.88–0.94K tok/s`), **>2x faster sampled thinking decode** (`321.9 tok/s` vs YASAKANI `156.0 tok/s`, because YASAKANI v0.6.2 disables DFlash2 when `temperature > 0`), fastest dynamic GPU vision (`0.49–0.54 s`), 512K `int8` / 1M `nvfp4` elastic context, and RadixArk-calibrated NVFP4 weights (`KLD 0.0196`, `95.69%` top-1 vs BF16).
2. Raw JSON files for every engine baseline and tuning step are preserved in [`results/`](results/).

---

## Basalt NVFP4 Optimization Progression (Verified Step-by-Step)

Every change was isolated and re-benchmarked on the same 51-check suite (~94–95 W):

| Step / Experiment | Intel | Code | JSON | Prose | Think (`T=1.0`) | PP 27K / 80K | Vision | Wall | Result File |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Baseline** (`f6f13ab`, MTP, 256K, `direct`) | 51/51 | 193.3 | 207.2 | 166.4 | 192.5 | 6,784 / 6,414 | 0.58 s | 82.3 s | [baseline_basalt_nvfp4.json](results/baseline_basalt_nvfp4.json) |
| **Exp 1** (`86f29b427` SM120 kernels, MTP, 256K) | 50/51 | 213.1 | 231.9 | 171.1 | 200.4 | 7,084 / 6,681 | 0.60 s | 84.5 s | [opt1_basalt_main_mtp_direct.json](results/opt1_basalt_main_mtp_direct.json) |
| **Exp 2** (`86f29b427` + **RadixArk DFlash2**, 256K) | 50/51 | 300.3 | 305.4 | 196.3 | 275.4 | 7,182 / 6,893 | **0.49 s** | 68.9 s | [opt2_basalt_main_dflash2_direct.json](results/opt2_basalt_main_dflash2_direct.json) |
| **Exp 3** (`+ ple-io ram, mmap-experts`, 256K) | 50/51 | 317.0 | 353.4 | 182.4 | 255.3 | 4,616 / 6,555 | 1.20 s | 70.1 s | [opt3_basalt_main_dflash2_ram.json](results/opt3_basalt_main_dflash2_ram.json) |
| **Exp 5** (`86f29b427`, 512K `int8`, 1 slot, `16M` cache) | 50/51 | 323.2 | 342.8 | 216.3 | 302.6 | 7,132 / 6,900 | **0.49 s** | 55.8 s | [opt5_basalt_main_dflash2_512k_1slot.json](results/opt5_basalt_main_dflash2_512k_1slot.json) |
| **Exp 7 (Winner)** (`9c51e137b`, 512K `int8`, 1 slot, `8G` RAM, `auto:32768`) | **50/51** | **340.8** | **358.8** | **218.6** | **321.9** | **7,181** / 6,938 | 0.54 s | **52.2 s** | [opt7_basalt_9c51e13_512k_1slot.json](results/opt7_basalt_9c51e13_512k_1slot.json) |
| **Exp 8 (4-Slot)** (`9c51e137b`, 512K `int8`, 4 slots, `#849` fixed) | **50/51** | 324.6 | 348.1 | 199.8 | 275.0 | 7,101 / **6,996** | 0.54 s | 54.5 s | [opt8_basalt_9c51e13_512k_4slots.json](results/opt8_basalt_9c51e13_512k_4slots.json) |
| **Exp 9 (1M Tier)** (`9c51e137b`, **1M `nvfp4` KV**, 1 slot) | 49/51 | 325.7 | 357.5 | 218.0 | 310.8 | 5,205 / 5,045 | 0.52 s | 57.2 s | [opt9_basalt_9c51e13_1m_nvfp4.json](results/opt9_basalt_9c51e13_1m_nvfp4.json) |

### Official `basalt-bench` Comparison (RTX 5090 Laptop 24 GB)

| Setup | Power | Token-Weighted Decode | `tg conv` | `tg struct` | `tg prose` | `pp16384` | `pp65536` | Result File |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| Basalt community row (`PR #1301`, `da89c7cab4`, MTP, WSL2) | 175 W | 330.3 | 269.0 | 357.6 | 256.4 | 6,496 | 7,621 | upstream `#1301` |
| This recipe (`86f29b427`, DFlash2, 512K `int8`, `auto`) | ~95 W | 355.4 | 203.1 | 463.3 | 180.2 | 6,602 | 7,061 | [basalt_bench_5090_perf_86f29b4.json](results/basalt_bench_5090_perf_86f29b4.json) |
| **This recipe (`9c51e137b`, DFlash2, 512K `int8`, `auto:32768`, `8G` RAM)** | **~95 W** | **374.6** | **225.3** | **489.2** | **202.8** | **6,730** | **7,078** | [sweep_9c51e13_auto_32768.json](results/sweep_9c51e13_auto_32768.json) |
| This recipe (`9c51e137b`, DFlash2, **1M `nvfp4` KV**, `auto:32768`) | ~95 W | 367.0 | 203.9 | 488.9 | 202.2 | 4,888 | 5,115 | [sweep_9c51e13_kv_nvfp4_1m.json](results/sweep_9c51e13_kv_nvfp4_1m.json) |

Additional validation:
- **196K Multi-Needle Recall:** [opt5_basalt_200k_needle.json](results/opt5_basalt_200k_needle.json) — `196,006` prompt tokens, `3/3` needles, `6,547.8 tok/s` prefill (`30.4 s`), `240.2 tok/s` decode, `23,540 MiB` VRAM, `100.0%` expert cache hit (`0.0%` PCIe).

---

## Native Windows 11 Build & Setup Recipe

### 1. Prerequisites
- **Visual Studio 2022 Build Tools** (`Desktop development with C++`, MSVC 19.44+, Ninja, CMake)
- **CUDA Toolkit 13.2** (compatible with NVIDIA driver 616.92 / CUDA UMD 13.4; CUDA 13.2 puts runtime DLLs in `CUDA\v13.2\bin\x64`, which the launcher scripts prepend to `PATH`)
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
```powershell
# Single-stream max speed (512K int8, DFlash2, dynamic GPU vision)
.\launch\launch_basalt.bat

# Multi-agent 4 concurrent slots (512K int8 elastic KV pool)
.\launch\launch_basalt_4slots.bat

# Full 1M context (1,048,576 tokens, nvfp4 KV)
.\launch\launch_basalt_1m.bat

# Stop all local servers
.\launch\stop.bat
```
- **OpenAI API:** `http://127.0.0.1:8091/v1` (model alias `qwen4-35b-a3b`)
- **Anthropic API:** `http://127.0.0.1:8091/v1/messages`
- **Live Stats UI:** `http://127.0.0.1:8091/`

---

## Reproducing the Benchmarks

### 51-Check Intelligence + Speed Baseline (~52 s)
```powershell
.\repos\basalt\.venv\Scripts\python.exe bench\bench_baseline.py `
  --name "Basalt NVFP4 + DFlash2 (512K int8)" `
  --url "http://127.0.0.1:8091" `
  --model "qwen4-35b-a3b" `
  --out "results\my_run.json"
```

### Official `basalt-bench` Standardized Suite
```powershell
$env:PATH = "C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin\x64;$env:PATH"
.\repos\basalt\bin\basalt-bench.exe `
  --model models\basalt\Qwen4-35B-A3B-NVFP4.basalt `
  -p 16384,65536 -t conv,struct,prose -o json `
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
│   ├── launch_basalt.bat             # Start single-stream 512K server (port 8091)
│   ├── launch_basalt_4slots.bat      # Start 4-slot 512K server (port 8091)
│   ├── launch_basalt_1m.bat          # Start 1M nvfp4 server (port 8091)
│   └── stop.bat                      # Stop local servers cleanly
├── bench/
│   ├── bench_baseline.py             # 51-check intelligence + multi-needle + throughput runner
│   ├── tasks_intel.py                # Deterministic code/math/MCQ/IF/tools/vision checks
│   └── bench_head_to_head.py         # Extended multi-depth speed & needle comparison script
└── results/                          # Raw JSON benchmark logs for all baselines and tuning runs
```

*(Comparison configs/launchers for Strata and YASAKANI from the initial 3-engine evaluation remain in `configs/` and `launch/` for reproducibility.)*

---

## Notes & Troubleshooting

- **Lenovo Legion 95 W vs 175 W EC cTGP:** Even when `GetSmartFanMode=3` (Performance), Lenovo's EC may keep `enforced.power.limit` stuck at `95 W` (`9,001–11,301 MHz` GDDR7) if `LenovoVantageService` / `LenovoProcessManagement` / `ImControllerService` are stopped or Performance mode was not re-applied after boot. Verify live wattage with `nvidia-smi --query-gpu=enforced.power.limit,power.max_limit,clocks.mem --format=csv`. Cycling `Fn+Q` (Balanced -> Performance) or setting Custom mode (`150 W` cTGP + `25 W` Dynamic Boost = `175 W`) in Legion Space / Lenovo Legion Toolkit unlocks the full `175 W` / `14,001 MHz` envelope.
- **CUDA 13.2 DLL path:** If `basalt.exe` fails to start with a missing `cudart64_13.dll` or `cublas64_13.dll`, ensure `C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin\x64` is on `PATH` (handled automatically by the launcher scripts).
- **Optional `--relaxed-drafting 0.5`:** All numbers in this repo use **exact lossless** verification (`lossy: []`). Passing `--relaxed-drafting 0.5` accelerates sampled (`temperature > 0`) decoding further while keeping greedy output bitwise identical, at the cost of relaxing exact sampling distribution fidelity.

## License

Recipe scripts, configs, and benchmark harness are released under the [Apache-2.0 License](LICENSE). Model weights are governed by [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) and [RadixArk/Qwen4-35B-A3B-Dflash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2) (Apache-2.0).
