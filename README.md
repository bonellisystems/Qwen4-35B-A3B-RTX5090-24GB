# Qwen4-35B-A3B on RTX 5090 Laptop (24 GB VRAM) — Wave 3 Overlord (`basalt-overlord` + Zero-GIL C++20)

![NVIDIA RTX 5090 Laptop 24 GB — Qwen4-35B-A3B Wave 3 Overlord 4K Retina Card](assets/rtx5090-overlord-wave3-4k.png)

## Canonical Benchmark Table (Thinking OFF & Effort `low` — `openllms-bench` Standard)

### Speed, Concurrency & Long-Context (`4K → 1M`)

| Metric | Thinking OFF | Effort `low` | Notes / Comparison |
|---|---:|---:|---|
| **`c=1` Prose** (`tok/s`) | **274.6** | **268.7** | `280.6` max · `55 ms` TTFT · `0` leaks ([`w3_openllms_c1_5w.json`](results/w3_openllms_c1_5w.json)) |
| **`c=1` Code** (`tok/s`) | **453.7** | **479.3** | `351.8` max · `42 ms` TTFT · `0` leaks |
| **`c=1` Chat** (`tok/s`) | **381.8** | **294.4** | `320.7` max · `60 ms` TTFT · `0` leaks |
| **`c=1` JSON** (`tok/s`) | **347.4** | **286.1** | `313.3` max · `52 ms` TTFT · **`9/9` valid JSON** |
| **`c=1` Agentic** (`tok/s`) | **429.7** | **307.4** | `290.5` max · `72 ms` (`26–32 ms` warm) · **`9/9` valid tools, `0` leaks** |
| **`c=1` Concurrency** (agg `tok/s`) | **356.2** | **452.0** | `0.28s` / `0.13s` p95 · `1.90 ms` / `2.02 ms` p95 ITL ([`w3_openllms_slo_off.json`](results/w3_openllms_slo_off.json), [`w3_openllms_slo_low.json`](results/w3_openllms_slo_low.json)) |
| **`c=4` Concurrency** (agg `tok/s`) | **798.9** | **659.3** | `199.7` / `164.8` tok/s/u · `0.26s` / `0.26s` p95 |
| **`c=8` Concurrency** (agg `tok/s`) | **945.3** | **825.2** | `118.2` / `103.2` tok/s/u · `0.46s` / `0.46s` p95 |
| **`c=16` Concurrency (Max GPU Slots)** | **1,021.4** | **912.2** | **`63.8` / `57.0` tok/s/u · `1.20s` / `1.09s` p95 · `12.2 / 14.1 ms` ITL** |
| **`c=32` Concurrency** (queued on 16 slots) | **1,011.0** | **583.9** | `32/32` OK · `5.26s` / `4.59s` p95 (cliff at `c=18`: `3.87s` / `2.57s`) |
| **`c=64` Concurrency** (`429` admission cap) | **991.9** | **557.3** | Clean `48/64` OK + `16×429`, `0` 5xx, flat `22.3 GiB` VRAM ([`w3_slo_itl_off.json`](results/w3_slo_itl_off.json)) |
| **`c=96` / `c=128` Concurrency** | VRAM-Capped (`24 GiB`) | VRAM-Capped (`24 GiB`) | Physical ceiling `16` active GPU slots + `48` inflight cap on `24 GiB` GDDR7 |
| **Peak Aggregate** (`tok/s`) | **1,058.9** (`c=15`) | **912.2** (`c=16`) | `70.6/u @ 1.00s` p95 (OFF) · `57.0/u @ 1.09s` p95 (`low`) |
| **Max Goodput SLO** (`<2s` p95 & `≥15/u`) | **`c=16`** (`1,021.4`) | **`c=16`** (`912.2`) | `63.84/u @ 1.20s` (OFF) · `57.01/u @ 1.09s` (`low`), `0` errors |
| **Cold Prefill `16K`** (`tok/s`) | **15,230** (`1.05s`) | — | `15,989` BPE · `4K 12,367` · `8K 14,305` · `1/1` RULER ([`w3_prefill_depth_4k_to_1m.json`](results/w3_prefill_depth_4k_to_1m.json)) |
| **Cold Prefill `32K`** (`tok/s`) | **14,970** eng (`12,260` E2E) | — | `31,034` BPE · `2.53s` E2E · `263.1` dec · `1/1` RULER |
| **Cold Prefill `64K`** (`tok/s`) | **16,502** eng (`15,452` E2E) | — | `61,060` BPE · `3.95s` E2E · `281.6` dec · `1/1` RULER |
| **Cold Prefill `128K`** (`tok/s`) | **15,246** (`8.42s`) | — | `128,387` BPE · **Warm `128K` TTFT `101.5 ms` (`99.98%` hit, `331.2` dec)** ([`w3_warm_cache_128k_1m.json`](results/w3_warm_cache_128k_1m.json)) |
| **Cold Prefill `256K`** (`tok/s`) | **14,683** (`16.62s`) | — | `244,015` BPE · `253.2` dec · `1/1` RULER |
| **Cold Prefill `512K`** (`tok/s`) | **12,350** (`41.56s`) | — | `513,227` BPE · `215.6` dec · `1/1` RULER (`12,476` eng) |
| **Cold Prefill `1M`** (`tok/s`) | **9,330** eng (`9,112` E2E) | — | `983,593` BPE (`107.9s`) · **Warm `1M` TTFT `222.9 ms` (`100.0%` hit, `277.8` dec)** · **`9/9` RULER** |
| **Decode @ `1M` Depth** (`tok/s`) | **178.6** (`200.6`–`277.8` warm) | **134.6** | Measured at `983,593–983,647` exact BPE tokens inside 24 GB VRAM (`0` spill) |

### Intelligence (UK AISI `inspect_ai` · `$0` Local Grading) & Voxel World Building

| Benchmark | Result (`low` / pure `d=1`) | Notes |
|---|---:|---|
| **Frontier IQ v2 Composite** (`10` pillars · `1,638` items) | **75.10 / 100** | `92.55 min`, `4.45M` tok (`645.7` comp t/s), `0` leaks / `0` empty / `2` cut / `0` kill / `1` err ([`w3_openllms_iq_frontier_v2.json`](results/w3_openllms_iq_frontier_v2.json)) |
| **OpenLLMs IQ v1 Composite** (`7` pillars · `1,108` items) | **78.72 / 100** | Pure `d=1` `low` effort on `NVFP4 + DFlash2` (`0` DSML leaks) |
| **AIME 2025 / AIME 2026** (`30 + 30`) | **86.67% / 80.00%** | Combined **`83.34%` (`50/60`)** |
| **HumanEval-164 Rush** (`164`) | **95.73%** (`157/164`) | **`78.0 s`** wall @ **`775.9 comp tok/s`** (`0` err/cut/leak) |
| **IFEval Strict** (`200`) | **85.83%** | `81.00%` prompt-strict · `87.78%` inst-strict · `90.03%` inst-loose |
| **GPQA Diamond** (`198`) | **85.35%** (`169/198`) | Graduate STEM (`0` truncations, `0` errors) |
| **APPS-Competition** (`30`) | **33.33%** (`10/30`) | Hard algorithmic coding (`low` effort, `0` truncations) |
| **MMLU-Pro** (`200` stratified) | **83.50%** (`167/200`) | 14 subjects (`100%` Math, Biology, Economics) |
| **BFCL v3 Tools** (`256` stratified) | **83.98%** (`215/256`) | `0` DSML leaks · **`7/7` `tool_audit.py --thinking-both` PASS** ([`w3_openllms_tool_audit.json`](results/w3_openllms_tool_audit.json)) |
| **BBEH Extra Hard** (`230` full v2) | **50.43%** (`116/230`) | Frontier IQ v2 (23 zero-saturation tasks) |
| **LiveBench** (`150` full v2) | **78.23%** | Contamination-free 5-domain (`Math 87.9%`, `Reasoning 80.0%`, `Lang 77.2%`) |
| **MuSR Deductive** (`150` full v2) | **71.33%** (`107/150`) | `Team 86.0%` · `Murder 64.0%` · `Object 64.0%` |
| **Voxel Race — 8 Worlds** (`ciru-ai/voxel-race`) | **`8/8` built (`6/8` rich WebGL)** | `170.1s`, `96,697` exact tok, `568.4` cal avg / **`821` GPU pk** ([2K sheet](assets/voxel_showcase/8w/voxel_8w_contact_2k.png), [`w3_voxel_8w.json`](results/w3_voxel_8w.json)) |
| **Voxel Race — 16 Worlds (MAX SLO)** | **`16/16` built (`9/16` rich / `11` GL)** | `286.0s`, `166,745` exact tok, `583.1` cal avg / **`827` GPU pk** ([2K sheet](assets/voxel_showcase/16w/voxel_16w_contact_2k.png), [`w3_voxel_16w.json`](results/w3_voxel_16w.json)) |

---

Reproducible native Windows 11 recipe, custom `sm_120` CUDA patch (`patches/basalt-overlord-sm120.patch`), Zero-GIL C++20 P-core router (`router-cpp/`), Sticky Epoch-Watermark `SIM` context compaction, execution-verified `-best4`/`-r5` tournament, opt-in `d=2` recurrent verification looping, Nighttime Dreaming (Tiers 1–3), and adversarial torture receipts for running **[Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B)** with **all 10,240/10,240 MoE experts resident in 24 GB VRAM**, **512K `int8` or 1M `nvfp4` elastic KV context (`9,330 tok/s` cold / `223 ms` warm 1M!)**, **16 concurrent SLO slots (`1,021–1,059 tok/s` canonical OFF / `912 tok/s` `low`)**, **Frontier IQ v2 `75.10 / 100` (`78.72` IQ v1)**, **lossless compact RadixArk DFlash2 + Dual-SAM drafting**, and **dynamic `0 MiB`-idle GPU vision** on a single **NVIDIA GeForce RTX 5090 Laptop GPU (24 GB, Blackwell `GB203` `sm_120`, 64 MB L2, 175 W)**.

> **Tested hardware:** Lenovo Legion Pro 7 16IAX10H (`83F5`), Intel Core Ultra 9 275HX (`8` P-cores + `16` E-cores), RTX 5090 Laptop GPU (`24,463 MiB` GDDR7 @ `14,301 MHz` / `896 GB/s`, `sm_120`, `82` SMs, `64.0 MiB` L2 / `40.0 MiB` persisting L2, PCIe Gen5 x16 `55.2 GB/s` H2D, `150 W` cTGP + `25 W` Dynamic Boost = `175 W`, driver `616.92` + `nvpcf.sys`, CUDA `13.2.78`), 64 GB DDR5 (`90.1 GB/s`), NVMe SSD, Native Windows 11 Pro 25H2.

---

## Apples-to-Apples Wave 3 Progression (RTX 5090 Laptop 24 GB @ 175 W)

| Category | Metric | Wave 1 (`9c51e137b`) | Wave 2 (`83d7602eb`) | **Wave 3 Overlord (`f65b1559f`)** | Delta / Receipt |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Official `basalt-bench` (512K `int8`, `lossy: []`)** | Token-weighted (`conv+struct+prose`) | `435.8 tok/s` | `518.3 tok/s` | **`547.55 tok/s`** | **+5.6% vs W2 · +23.7% vs stock · +65.8% vs PR #1301** · [`w3_overlord_final_512k_int8.json`](results/w3_overlord_final_512k_int8.json) |
| **Official `basalt-bench` (512K `int8`, `lossy: []`)** | `struct` / `conv` / `prose` / `grammar` | `591.5 / 246.1 / 224.4 / —` | `686.2 / 309.3 / 274.7 / 326.5` | **`732.6 / 322.6 / 285.8 / 341.3`** | **Bit-identical acceptance rates**, boot **`34 s → 20 s` (`-41%`)** |
| **Official `basalt-bench` (1M `nvfp4` KV, `lossy: []`)** | Weighted (`struct` / `conv` / `prose` / `grammar`) | `450.8` (`594.3 / 238.6 / 220.9`) | `507.5` (`675.2 / 317.6 / 267.3 / 353.9`) | **`537.04`** (**`721.4 / 333.7 / 278.3 / 369.8`**) | **+5.8% decode vs W2**, **`pp65k 16,502 eng` (+53.7% vs W2)** · [`w3_overlord_final_1m_nvfp4.json`](results/w3_overlord_final_1m_nvfp4.json) |
| **Cold Prefill Ladder (`16K → 1M` / `998.8K`)** | `32K` / `64K (1M)` / `256K (1M)` / `512K` / **`1M`** | `— / 6.4K / — / — / —` | `— / 10.7K / — / — / —` | **`15.0K / 16.5K / 14.7K / 12.5K / 9,330`** | **`998,849` tokens in `107.1 s` cold inside 24 GB VRAM (`0` spill)** · [`w3_prefill_ladder_1m_nvfp4.json`](results/w3_prefill_ladder_1m_nvfp4.json) |
| **51-Check Suite (`d=1`, 512K `int8`, C++20)** | Code / JSON / Prose / Think (`T=1.0`) | `403.1 / 436.9 / 247.3 / 364.9` | `473.5 / 498.3 / 296.9 / 453.8` | **`459.6 (484 dir) / 546.9 / 297.4 / 510.9`** | **`+12.6%` thinking (`+70%` vs `qwengine v2.1`), `33.3 s` wall (`-10.5%`)** · [`w3_overlord_51check_d1.json`](results/w3_overlord_51check_d1.json) |
| **Long-Context Needles (`27K / 80K / 332K`)** | Prefill (`27K / 80K / 332K`) + Recall | `8.3K / 8.4K / —` | `9.7K / 9.3K / 8.8K` (`37.8 s`) | **`13.5K / 12.8K / 12.1K` (`27.5 s`)** | **`9/9` (`100%`) needles**, **`332K` TTFT `-27.1%`**, **beats `qwengine v2.1` `+6.5%` @ 80K** · [`w3_overlord_256k_needle.json`](results/w3_overlord_256k_needle.json) |
| **MAX Goodput SLO (`p95 < 2.0s` & `≥ 30 t/s/u`)** | 16-slot `131K int8` jagged ladder (`c=1..64`) | `4` slots unverified | `c=16`: `487.6` agg (`1.44s` p95) | **`c=16` MAX SLO: `501.6` agg (`1.37s` p95) · `c=15` pk `506.7`** | `c=64`: `48` ok + `16×429`, `0` 5xx, `0` leaks, flat `22,854 MiB` VRAM · [`w3_jagged_slo.json`](results/w3_jagged_slo.json) |
| **Intelligence, Parity & Constrained JSON** | 51-check `d=1` / Greedy Parity / GBNF JSON | `50/51` (`7/8` code), `51/51` `d=2` | `50/51` (`8/8` code) · `8/8` · `50/50` | **`50/51` (`8/8` code, `10/10` math)** · **`8/8` bit-exact** · **`50/50` (`174.5ms` p95)** | `0` tag leaks, `0.347 s` dynamic GPU vision (`0 MiB` idle), `11/11` router tests · [`w3_parity_overlord.json`](results/w3_parity_overlord.json), [`w3_json_torture_50.json`](results/w3_json_torture_50.json) |
| **Silicon, Chaos & 30-Min Thermal Gates** | SASS / `memcheck` / 10K Chaos / 30m Soak | Not run | `10K/10K`, `497.0 t/s` (`133.8W`, `77°C`) | **`0 LOCAL` / `0` odd-`UR` (7 CUDA TUs) · `0` `memcheck` err (`exit=0`)** | Verified `10K/10K` Chaos & 30-min soak (`0.00 MiB` drift, `0.076%` router CPU) on same C++20 router & 175 W envelope · [`w2_chaos_10k.json`](results/w2_chaos_10k.json), [`w2_thermal_soak_30m.json`](results/w2_thermal_soak_30m.json) |

---

## Wave 3 Overlord Engineering Wins (`patches/basalt-overlord-sm120.patch`)

Built cleanly on upstream Basalt `v0.8.0` (`2d308e504e` → `f65b1559f`, 29 files, `0 LOCAL` spills, `0` odd-`UR` `LDGSTS`, `0` `compute-sanitizer memcheck` errors):

1. **Hybrid Dual-Precision `dense_i8` Prefill + Exact `Q6_K` Short-Prefill/Decode (`+45%` to `+54%` `pp65k`, `9,330 tok/s` @ `1M`, `8/8` Greedy Parity):**
   - Synthesizes all 270 `dense_i8` projections on-the-fly from legacy packs (`250` `Q6_K` + `20` `BF16` `indexer.{q,k}_proj`, `1,355 MiB` VRAM when `batch <= 4`; auto-disabled on `16`-slot serving to stay well below the `23.2 GiB` VRAM cliff) while keeping compact `6.56 bpw` `Q6_K` resident in `native_data`.
   - Routes long-context prefill chunks (`T > 512`, configurable via `--exp dense_i8_min_t`) through Blackwell **`i8_multi` INT8 Tensor Cores** (`16,502 tok/s` `pp65k`, `12,778 tok/s` @ `80K`, `12,082 tok/s` @ `332K`, `9,330 tok/s` @ `998.8K` / `1M`), while short prompts (`T <= 512`) and all decode steps stay on **100% bit-exact `Q6_K` + `Q8_0` `hc8`**, preserving `8/8` greedy parity and `50/51` (`8/8` code, `10/10` math) intelligence with zero drift.
   - *(Note: On-the-fly `hc_fp8` synthesis is included as opt-in `--exp hc_fp8_synth=1` for research—it pushes `wt3` to `575.0 tok/s` and `pp65k` to `18,034 tok/s`, but E4M3FN W8A8 hyper-connection quantization drifts greedy parity to `5/8` and `51-check` to `48/51`, so default stays bit-exact `0`.)*
2. **82-SM Mobile Blackwell Hardware `cp.async.bulk` TMA MoE (`moe_tile.cu`, `+5.6%` Bit-Exact Decode):**
   - Upstream Basalt restricted `GateUpSmallBulk` and `DownBulk` (`cp.async.bulk` TMA + `evict_first_policy()`) to `integrated != 0 && sms <= 64`, locking out discrete 82-SM mobile Blackwell dies. Unlocking `kCompactSmMax = 96` cut per-expert launch/copy overhead, dropped `gate_up_tma` + `down_tma` + `combine` from `28.3% → 24.7%` of GPU time, and jumped bit-exact `tg struct` from `686.2 → 732.6 tok/s`.
3. **Full-Pipeline `L2::evict_first` Protection of the `64 MiB` L2 SRAM (`hc_fused`, `dense_tc`, `native_bf16`, `-34%` `hc_fused` Latency):**
   - Added `createpolicy.fractional.L2::evict_first.b64` + `.L2::cache_hint` (and removed `L2_256B` promotion) on cold streaming `hc8` TMA loads (`366 MiB/step`), `dense_tc` `cp.async.bulk` loads (`200+ MiB/step`), and `__ldcs` + `x2048` `RB=4` tiled kernels for `T=2..8` in `native_bf16.cu` (`0 LOCAL` spills). Slashed `hc_fused_kernel<T=2>` median latency from **`20.9 µs → 13.8 µs` (`-34%`)** and cut cold engine boot from **`34 s → 20 s` (`-41%`)**.
4. **Wave 2 Foundation Retained (`149 MiB` NVFP4/Q8 DFlash2, `49 MiB` Compact Plain `int8` Draft Head, `40 MiB` Persisting L2 GDN Pinning, Startup Graph Pre-Capture, Zero-VRAM `Dual-SAM`, Zero-GIL C++20 96-Worker P-Core Router, `SIM` Compaction, `-best4`/`-r5`):**
   - Keeps DFlash2 overhead at `0.80–0.94 ms`, pins the 30-layer FP32 GDN recurrent state in `40 MiB` Persisting L2 (`l2_persist_target=3`), runs `0.076%` router CPU, and enforces strict `400` anti-spoofing, graceful `413`, and deterministic `429` admission control (`11/11` unit & property tests passing).

---

## 5-Way Head-to-Head Engine Matrix (RTX 5090 Laptop 24 GB)

Every engine was benchmarked on the exact same frozen 51-check deterministic suite ([bench/bench_baseline.py](bench/bench_baseline.py)) on the exact same laptop (untouched base weights):

| Engine & Pack | Power | Intel (51) | Code (`T=0`) | JSON (`T=0`) | Prose (`T=0`) | Think (`T=1.0`) | PP 27K / 80K | Vision | Max Ctx (24 GB) | Idle VRAM | Wall |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Basalt Overlord W3 (`f65b1559f`, Hybrid i8+Q6K, C++20)** | **175 W** | **50/51** *(8/8 code, 10/10 math)* | **459.6** *(484 dir)* | **546.9** | **297.4** | **510.9** | **13,458 / 12,778** | 0.347 s *(0M)* | **512K `int8` / 1M `nvfp4`** *(1M 9.3K)* | 21,886 MiB | **33.3 s** |
| **Basalt Overlord W2 (`83d7602eb`, DFlash2+SAM, C++20)** | **175 W** | **50/51** *(8/8 code)* | 473.5 | 498.3 | 296.9 | 453.8 | 9,709 / 9,319 | 0.370 s *(0M)* | **512K `int8` / 1M `nvfp4`** *(332K 3/3)* | **20,530 MiB** | 37.2 s |
| **qwengine v2.1** (`40c0f48d`, CUDA 13.4, `k8v8`, Integral NVFP4) | **175 W** | 49/51 | 326.0 *(889 cached)* | 483.4 | 210.0 | 300.4 | 9,196 / 11,999 | **0.277 s** *(852M)* | `135K` (`--ctx auto` w/ Vis) · FIFO only | 21,684 MiB | 42.0 s |
| **Basalt Wave 1 (`9c51e137b`, BF16 DFlash2)** | **175 W** | 50/51 *(7/8 code)* | 403.1 *(427 4s)* | 436.9 *(451 4s)* | 247.3 | 364.9 | 8,318 / 8,407 | 0.48–0.51 s *(0M)* | 512K `int8` / 1M `nvfp4` | 21,510 MiB | 45.5 s |
| **YASAKANI v0.6.2 P2 `hq24`** (3-bit, DFlash2 `T=0` only) | 95 W | 50/51 | 349.7 | 407.3 | 216.8 | 156.0 *(no draft)* | 943 / 879 | 0.78 s | 512K `rotg4` | 20,974 MiB | — |
| **Strata `UD-IQ4_XS`** (`qwen4-opt`, MTP) | 95 W | 50/51 | 245.3 | 282.6 | 227.7 | 235.2 | 3,839 / 4,229 | 1.10 s | 192K `int8` | 23,194 MiB | — |

**Key empirical takeaways from the `qwengine v2.1` (`2026-12-16` release) head-to-head:**
- **Wave 3 Clean Sweep on Fresh Workloads:** `basalt-overlord` Wave 3 now beats `qwengine v2.1` across **BOTH fresh decode AND long-context prefill**: **+41–48% on fresh code** (`460–484` vs `326`), **+13% on JSON** (`547` vs `483`), **+42% on prose** (`297` vs `210`), **+70% on sampled thinking** (`511` vs `300`), **+46% on 27K prefill** (`13.5K` vs `9.2K`), and **+6.5% on 80K prefill** (`12.8K` vs `12.0K`), while fitting **3.8×–7.7× deeper context** (`512K–1M` vs `135K`), serving **16 concurrent SLO slots** (vs single-stream FIFO), and enforcing **strict GBNF JSON** (`50/50`).
- **Where `qwengine v2.1` still shines:** Standing GPU vision latency (`0.277 s` vs dynamic `0.347 s`) and **`888.9 tok/s`** on `qwengine-bench --coding-chat` when repeated prompts hit its cross-request suffix cache (`589.1 tok/s` uncached). Native Windows build required patching an unguarded `<dlfcn.h>` in PR #1 (`patches/qwengine-v21-win32-webp.patch`).

---

## Config Tier Picker (24 GB VRAM)

| Profile | Config | Launch Script | Context & Slots | Verified Wave-3 Speed (`f65b1559f` @ 175 W) | Best For |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Single-Stream Max Speed (Recommended)** | [configs/basalt_config.json](configs/basalt_config.json) | [launch/launch_basalt.bat](launch/launch_basalt.bat) | **512K `int8`**, `1` slot | **547.6** `basalt-bench` (`733` struct / `323` conv / `286` prose / `341` gram) · **547** JSON / **511** think / **484** code · **14.6K** pp65k · **332K 3/3 (`12.1K`)** | Daily local coding, reasoning, long docs |
| **2. Multi-Agent 4-Slot** | [configs/basalt_config_4slots.json](configs/basalt_config_4slots.json) | [launch/launch_basalt_4slots.bat](launch/launch_basalt_4slots.bat) | **512K `int8`**, `4` slots | Shared 512K elastic KV pool, `100%` VRAM experts + hybrid `dense_i8` prefill | IDE + parallel subagents |
| **3. High-Concurrency 16-Slot SLO** | [configs/basalt_config_16slots.json](configs/basalt_config_16slots.json) | [launch/launch_basalt_16slots.bat](launch/launch_basalt_16slots.bat) | **131K `int8`**, `16` slots | **`c=16` MAX SLO** (`501.6` agg, `1.37s` p95, `34.9` min t/s) · **`c=15` pk `506.7`** · `22.3 GiB` flat (`dense_i8` auto-off >4 slots) | Multi-agent swarms / team LAN serving |
| **4. Full 1M Context (`nvfp4` KV)** | [configs/basalt_config_1m.json](configs/basalt_config_1m.json) | [launch/launch_basalt_1m.bat](launch/launch_basalt_1m.bat) | **1M `nvfp4`**, `1` slot | **537.0** `basalt-bench` (`721` struct / `334` conv / `278` prose / `370` gram) · **`16,502`** pp65k · **`14,652`** pp256k · **`12,476`** pp512k · **`9,330`** @ **1M** | Whole-repo / 1M context on 24 GB |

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

## Silicon Bottleneck Receipt (`nsys --cuda-graph-trace=node` — Wave 2 → Wave 3 Delta)

Node-level CUDA Graph profiling of full `10,240/10,240` expert decode on `f65b1559f` (`cuda_gpu_kern_sum`) confirms every Wave 3 win and names the **exact next physical bottlenecks**:

1. **`hc_fused_kernel<T=2>` dropped from `14.8%` (`20.9 µs` avg) → `9.8%` (`13.8 µs` avg, `13.7 µs` med = `-34%`)** via `L2::evict_first` TMA cache hints and disabling `L2_256B` promotion on cold `hc8` matrices.
2. **TMA NVFP4 MoE (`gate_up_tma` `12.0%` + `down_tma` `7.6%` + `combine` `5.1%` = `24.7%`, down from Wave 2's `28.3%`)** after unlocking 82-SM `GateUpSmallBulk`/`DownBulk` `cp.async.bulk` TMA — now physically near the `896 GB/s` 256-bit GDDR7 + `175 W` mobile TGP roofline; next leap requires persistent warp-specialized `gate_up + SwiGLU + down + combine` mega-kernel fusion.
3. **30-Layer GDN Persistent `k_mid` (`9.3%` `T=2` + `2.3%` `T=8` = `11.6%`, `35.5 µs` med `T=2` / `44.3 µs` med `T=8`):** Currently `67%` resident (`40 MiB` Persisting L2 over `60 MiB` FP32 GDN state); calibrated BF16/FP16 GDN recurrent state (`30 MiB`) would achieve `100%` (`hitRatio=1.00`) on-die L2 SRAM residency.
4. **Cold Long-Context Prefill Closed & Surpassed (`16,502 tok/s` `pp65k`, `12,778` @ `80K`, `9,330` @ `998.8K`):** Hybrid `dense_i8` (`i8_multi`) overtook `qwengine v2.1` (`12.0K` @ 80K); next prefill frontier is FP8 E4M3 attention QK^T and fused `hc_fp8` with calibrated per-group scaling to achieve zero-drift FP8 hyper-connections.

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
