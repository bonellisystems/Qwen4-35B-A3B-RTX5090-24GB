# Qwen4-35B-A3B on RTX 5090 Laptop (24 GB VRAM) — Basalt NVFP4 + DFlash2

Reproducible native Windows 11 recipe, configs, launchers, and intelligence + throughput benchmarks for running **[Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B)** with **all 10,240/10,240 MoE experts resident in 24 GB VRAM**, **512K elastic `int8` KV context**, **lossless RadixArk DFlash2 block drafting**, **dynamic GPU vision**, and **OpenAI + Anthropic APIs** on a single **NVIDIA GeForce RTX 5090 Laptop GPU (24 GB, Blackwell `sm_120`)**.

> **Tested hardware & power envelope:** RTX 5090 Laptop GPU (`24,463 MiB` VRAM, `sm_120`, 82 SMs, driver `616.92`, CUDA `13.2.78`), 64 GB DDR5, NVMe SSD, Windows 11 native. All measurements below were captured under the **~94 W Balanced laptop power cap** (`9,001 MHz` GDDR7 vs `14,001 MHz` max / `175 W` Performance ceiling — flipping to 175 W Performance mode gives substantial extra headroom).

---

## Headline Results (Basalt `main` `86f29b427` + RadixArk NVFP4 + DFlash2 @ ~94 W)

- **Decode (lossless DFlash2, 512K `int8`):** **323.2 tok/s** code · **342.8 tok/s** JSON · **302.6 tok/s** sampled thinking (`temp=1.0`) · **216.3 tok/s** prose
- **Official `basalt-bench` (`lossy: []`, 512K `int8`):** **456.0 tok/s** structured output (`96.7%` accept, `7.29 tok/window`) · **213.9 tok/s** conv · **169.7 tok/s** prose · **6,676 tok/s** 16K prefill · **7,053 tok/s** 64K prefill
- **Long-context recall (196,006 tokens on 24 GB):** **3/3 exact needles** · **6,548 tok/s** prefill (`30.4 s` TTFT) · **240.2 tok/s** decode at 196K depth · `100.0%` expert cache hit (`0.0%` PCIe) · `23,540 / 24,463 MiB` VRAM
- **Dynamic GPU Vision:** **0.49 s** (borrows expert slots only during image encode; `0 MiB` standing VRAM)
- **Intelligence Gate (51 programmatic checks, zero LLM judge):** **51/51 (100.0%)** baseline / **50/51 (98.04%)** tuned (10/10 math, 12/12 hard STEM/CS MCQ, 8/8 strict IF, 6/6 OpenAI tool calling & abstention, 1/1 vision, 6/6 multi-needle)
- **VRAM footprint:** `21,362 MiB` idle (`10,240/10,240` experts 100% VRAM-resident, zero-doorbell CUDA graphs with 209 PDL launches), `22,340 MiB` peak at 80K, `23,540 MiB` peak at 196K

---

## Config Tier Picker (24 GB VRAM)

| Profile | Config | Launch Script | Context & Slots | Best For |
| :--- | :--- | :--- | :--- | :--- |
| **Single-Stream Max Speed (Recommended)** | [configs/basalt_config.json](configs/basalt_config.json) | [launch/launch_basalt.bat](launch/launch_basalt.bat) | **512K `int8`**, `max-running: 1` | Local coding, reasoning, long-doc analysis (`323` code / `343` JSON / `303` thinking tok/s) |
| **Multi-Agent / Concurrent** | [configs/basalt_config_4slots.json](configs/basalt_config_4slots.json) | [launch/launch_basalt_4slots.bat](launch/launch_basalt_4slots.bat) | **512K `int8`**, `max-running: 4` | Parallel subagents / IDE + chat sharing one KV pool (`320` code / `331` JSON / `279` thinking tok/s) |

**Why `ple-io: direct` + `ple-row-cache: 16777216` instead of `ple-io: ram`?**
- Qwen4-35B-A3B has a `20.3 GiB` Layer-2 PLE n-gram table (`Q8_0`).
- Using `ple-io: direct` with a 16M-row RAM cache (`~1.5 GiB` RAM) keeps `resident-experts` pinned for **~7.1K tok/s prefill** and **0.49 s vision** while staying completely safe on 32–64 GB laptops with browsers, IDEs, and WSL2 open.
- On 64+ GB systems with >30 GB free RAM, overriding `--ple-io ram --mmap-experts` pushes greedy JSON/code decode slightly higher (`353` JSON / `317` code), at the cost of cold disk expert refills during the first large prefill (`4.6K` vs `7.1K`) and dynamic vision (`1.20 s` vs `0.49 s`).

---

## Why Basalt NVFP4? (4-Way Engine Baseline)

All four contenders were benchmarked on the exact same frozen 51-check intelligence + speed suite ([bench/bench_baseline.py](bench/bench_baseline.py)) on this RTX 5090 Laptop 24 GB (~94 W) before applying engine optimizations:

| Engine & Pack | Intel (51) | Code (`T=0`) | JSON (`T=0`) | Prose (`T=0`) | Think (`T=1.0`) | PP 27K / 80K | Vision | Context | VRAM (MiB) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Basalt NVFP4 (baseline `f6f13ab`, MTP)** | **51/51** | 193.3 | 207.2 | 166.4 | 192.5 | **6,784 / 6,414** | **0.58 s** | 256K `int8` | **20,518–21,846** |
| **Strata `UD-IQ4_XS` (`qwen4-opt`, MTP)** | 50/51 | 245.3 | 282.6 | **227.7** | **235.2** | 3,839 / 4,229 | 1.10 s | 192K `int8` | 23,194–23,254 |
| **YASAKANI v0.6.2 P2 `hq24` (DFlash2 Q8)** | 50/51 | **349.7** | **407.3** | 216.8 | 156.0 *(no draft)* | 943 / 879 | 0.78 s | **512K** `rotg4` | 20,974–21,580 |
| **YASAKANI v0.6.2 P1 `max32` (DFlash2 Q8)** | 49/51 | 341.2 | 323.0 | 164.7 | 110.4 *(no draft)* | 767 / 715 | 1.69 s | **512K** `rotg4` | 22,444–23,048 |
| **Basalt NVFP4 Tuned (`86f29b427` + DFlash2)** | **50/51** | **323.2** | **342.8** | **216.3** | **302.6** | **7,132 / 6,900** | **0.49 s** | **512K `int8`** | **21,362–22,340** |

Key takeaways:
1. **Basalt NVFP4 + DFlash2** combines **7–8x faster long-context prefill** (`6.9–7.1K tok/s` vs YASAKANI `0.88–0.94K tok/s`), the **fastest sampled thinking decode** (`302.6 tok/s`, since YASAKANI v0.6.2 disables DFlash2 whenever `temperature > 0`), **fastest vision** (`0.49 s`), **512K elastic `int8` context**, and **RadixArk-calibrated NVFP4 weights** (`KLD 0.0196`, `95.69%` top-1 vs BF16).
2. Raw JSON files for every engine baseline are preserved in [`results/`](results/).

---

## Basalt NVFP4 Optimization Progression (Verified Step-by-Step)

Every change was isolated and re-benchmarked on the same 51-check suite at ~94 W:

| Step / Experiment | Intel | Code | JSON | Prose | Think (`T=1.0`) | PP 27K / 80K | Vision | Wall Time | Result File |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Baseline** (`f6f13ab`, MTP, 256K, `direct`) | 51/51 | 193.3 | 207.2 | 166.4 | 192.5 | 6,784 / 6,414 | 0.58 s | 82.3 s | [baseline_basalt_nvfp4.json](results/baseline_basalt_nvfp4.json) |
| **Exp 1** (`86f29b427` SM120 kernels, MTP, 256K) | 50/51 | 213.1 | 231.9 | 171.1 | 200.4 | 7,084 / 6,681 | 0.60 s | 84.5 s | [opt1_basalt_main_mtp_direct.json](results/opt1_basalt_main_mtp_direct.json) |
| **Exp 2** (`86f29b427` + **RadixArk DFlash2**, 256K) | 50/51 | 300.3 | 305.4 | 196.3 | 275.4 | **7,182** / 6,893 | **0.49 s** | 68.9 s | [opt2_basalt_main_dflash2_direct.json](results/opt2_basalt_main_dflash2_direct.json) |
| **Exp 3** (`+ --ple-io ram --mmap-experts`, 256K) | 50/51 | 317.0 | **353.4** | 182.4 | 255.3 | 4,616 / 6,555 | 1.20 s | 70.1 s | [opt3_basalt_main_dflash2_ram.json](results/opt3_basalt_main_dflash2_ram.json) |
| **Exp 4** (`512K int8`, **4 slots**, `16M` row cache) | 49/51 | 319.9 | 330.7 | 174.4 | 278.6 | 7,123 / **6,993** | 0.52 s | 58.0 s | [opt4_basalt_main_dflash2_512k_4slots.json](results/opt4_basalt_main_dflash2_512k_4slots.json) |
| **Exp 5 (Winner)** (`512K int8`, **1 slot**, `16M` row cache) | **50/51** | **323.2** | 342.8 | **216.3** | **302.6** | 7,132 / 6,900 | **0.49 s** | **55.8 s** | [opt5_basalt_main_dflash2_512k_1slot.json](results/opt5_basalt_main_dflash2_512k_1slot.json) |

Additional validations on the winning **Exp 5** config:
- **196K Multi-Needle Recall:** [opt5_basalt_200k_needle.json](results/opt5_basalt_200k_needle.json) — `196,006` prompt tokens, `3/3` needles, `6,547.8 tok/s` prefill (`30.4 s`), `240.2 tok/s` decode, `23,540 MiB` VRAM, `100.0%` expert cache hit (`0.0%` PCIe).
- **Official `basalt-bench`:** [basalt_bench_5090_24gb.json](results/basalt_bench_5090_24gb.json) — `456.0 tok/s` struct (`96.7%` accept, `7.29 tok/win`), `213.9` conv, `169.7` prose, `6,676` pp16k, `7,053` pp64k.

---

## Native Windows 11 Build & Setup Recipe

### 1. Prerequisites
- **Visual Studio 2022 Build Tools** (`Desktop development with C++`, MSVC 19.44+, Ninja, CMake)
- **CUDA Toolkit 13.2** (compatible with NVIDIA driver 616.92 / CUDA UMD 13.4; **note:** CUDA 13.2 places runtime DLLs in `CUDA\v13.2\bin\x64`, which the launcher scripts prepend to `PATH`)
- **`uv`** and **Hugging Face CLI (`hf`)**

### 2. Clone & Build Basalt (`sm_120`, `qwen4exp`)
```powershell
git clone https://github.com/jesdga95/basalt.git repos/basalt
cd repos/basalt
git checkout 86f29b427   # or latest main

# Create Python 3.12 runtime venv (required by Basalt server)
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
cd ..\..

# Build native Windows sm_120 release binaries (basalt.exe, basalt-bench.exe, basalt-probe.exe, basalt-vision.exe)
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
*(Alternatively, you can download [jesdga/Qwen4-35B-A3B-Basalt](https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt), which ships DFlash2 pre-attached from Qwen's BF16 checkpoint, or convert [RadixArk/Qwen4-35B-A3B-NVFP4](https://huggingface.co/RadixArk/Qwen4-35B-A3B-NVFP4) directly via `repos/basalt/tools/convert/convert.py`.)*

### 4. Launch the Server
```powershell
# Single-stream max speed (512K int8, DFlash2, dynamic GPU vision)
.\launch\launch_basalt.bat

# Or 4 concurrent slots (512K int8 elastic KV pool)
.\launch\launch_basalt_4slots.bat

# Stop all local servers
.\launch\stop.bat
```
- **OpenAI API:** `http://127.0.0.1:8091/v1` (model alias `qwen4-35b-a3b`)
- **Anthropic API:** `http://127.0.0.1:8091/v1/messages`
- **Live Stats UI:** `http://127.0.0.1:8091/`

---

## Reproducing the Benchmarks

### 51-Check Intelligence + Speed Baseline (~56 s)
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
  -- --drafter dflash2 --kv int8 --max-context 524288 --ple-io direct --ple-row-cache 16777216
```

---

## Repository Layout

```text
├── README.md
├── LICENSE
├── build_basalt.bat                  # Native Windows CUDA 13.2 / SM120 build script
├── configs/
│   ├── basalt_config.json            # Recommended: 512K int8, 1 slot, DFlash2, 16M PLE row cache
│   └── basalt_config_4slots.json     # Multi-agent: 512K int8, 4 concurrent slots
├── launch/
│   ├── launch_basalt.bat             # Start single-stream server (port 8091)
│   ├── launch_basalt_4slots.bat      # Start 4-slot concurrent server (port 8091)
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

- **Laptop Power Profile (`95 W` vs `175 W`):** On Lenovo Legion / Windows laptops, Balanced thermal mode caps the RTX 5090 Laptop GPU to `95 W` (`9,001 MHz` GDDR7). Switching to Performance/Turbo mode unlocks up to `175 W` and `14,001 MHz` GDDR7 (+55% memory bandwidth).
- **CUDA 13.2 DLL path:** If `basalt.exe` fails to start with a missing `cudart64_13.dll` or `cublas64_13.dll`, ensure `C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.2\bin\x64` is on `PATH` (handled automatically by `launch_basalt.bat`).
- **Optional `--relaxed-drafting 0.5`:** All numbers in this repo use **exact lossless** verification (`lossy: []`). Passing `--relaxed-drafting 0.5` accelerates sampled (`temperature > 0`) decoding further while keeping greedy output bitwise identical, at the cost of relaxing exact sampling distribution fidelity.

## License

Recipe scripts, configs, and benchmark harness are released under the [Apache-2.0 License](LICENSE). Model weights are governed by [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) and [RadixArk/Qwen4-35B-A3B-Dflash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2) (Apache-2.0).
