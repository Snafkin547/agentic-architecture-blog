---
title: "Part 21: LLM Quantization Explained — FP8, INT8, AWQ, GPTQ & FP4 Trade-offs"
description: "Choosing the right weight and activation quantization scheme to slash GPU VRAM and unlock higher throughput with minimal accuracy loss."
series: "Production Agentic AI Architecture"
episode: 21
layer: "Layer 4: Optimization"
tags: ["llm", "gpu", "ai", "performance"]
published: false
scheduled_date: "2027-02-12"
---

> **Series:** *Production Agentic AI Architecture* — Part 21 of 27 (Layer 4: Optimization)

Because LLM token generation (Decode) is bottlenecked by HBM memory bandwidth rather than compute FLOPs, serving 16-bit weights leaves GPU Tensor Cores starved while doubling hardware bills. Quantization shrinks weight and KV-cache footprints into 8-bit formats with virtually zero accuracy loss—or into 4-bit formats that halve VRAM again, at the risk of breaking strict JSON tool calls and multi-step reasoning unless recovered with QAT.

## 1. Core Principle: Trading Numerical Precision for Memory Bandwidth

Every generated token requires streaming the entire active model weight matrix from HBM into on-chip registers. Cutting bytes per parameter and per KV-Cache entry directly lifts tokens-per-second throughput and reduces the number of GPUs required to host a model.

- **8-Bit Formats (`FP8` / `INT8`):** Halve VRAM footprint and nearly double throughput while preserving strict reasoning and tool-calling fidelity—the practical production default on modern GPUs.
- **4-Bit Formats (`INT4 AWQ / GPTQ` / `FP4`):** Quarter VRAM relative to 16-bit so a 70B model fits on a single GPU, but introduce non-trivial degradation on code syntax, long Chain-of-Thought logic, and strict JSON schemas unless paired with Quantization-Aware Training (Part 20).

## 2. Production Precision Formats Compared

Here is how the five primary serving formats compare on static memory footprint (using a 70B parameter model as reference), throughput, and production accuracy:

| Format | Precision Scheme | Memory / 70B Weights | Throughput Impact | Accuracy & Target Hardware |
| :--- | :--- | :--- | :--- | :--- |
| `BF16` / `FP16` | 16-bit float baseline | 2 bytes (~140 GB) | 1.0x baseline | Lossless reference; heavy HBM pressure at high concurrency |
| `FP8` (`W8A8`) | 8-bit float weights & activations | 1 byte (~70 GB) | 1.8x–2.0x (Hopper / Blackwell) | Under 0.3%–0.5% variance; enterprise default on H100/H200/Blackwell |
| `INT8 SmoothQuant` | 8-bit int weights & activations | 1 byte (~70 GB) | 1.6x–1.9x (Ampere A100 / L4) | High quality after offline outlier migration; older GPUs without FP8 |
| `INT4 AWQ / GPTQ` | 4-bit weights, 16-bit activations (`W4A16`) | 0.5 bytes (~35 GB) | 2.2x–2.7x (low batch sizes) | Fits 70B on one 48/80 GB GPU; 3%–10%+ drop on JSON, code, CoT |
| `FP4` (`NVFP4`) | Native 4-bit float with micro-scaling | 0.5 bytes (~35 GB) | Native Blackwell Tensor Core speedup | Better outlier range than uniform INT4; pair with QAT for strict agents |

### 1. BF16 / FP16 (16-Bit Baseline)

- **Memory Footprint:** 2 bytes per parameter (roughly 140 GB for 70B static weights alone).
- **Throughput Impact:** 1.0x baseline speed.
- **Accuracy Profile:** Lossless reference quality, but rarely cost-effective for high-concurrency serving due to severe HBM bandwidth pressure.

### 2. FP8 / W8A8 (8-Bit Floating Point for Weights and Activations)

- **Memory Footprint:** 1 byte per parameter (cuts 70B static weights to roughly 70 GB).
- **Throughput Impact:** 1.8x to 2.0x higher throughput on NVIDIA Hopper (H100/H200) and Blackwell GPUs via native FP8 Tensor Cores.
- **Accuracy Profile:** Virtually lossless (under 0.3%–0.5% variance across reasoning, coding, and JSON schema benchmarks) because keeping a floating-point exponent preserves dynamic range for Transformer activation outliers. Enterprise default on modern GPUs.

### 3. INT8 SmoothQuant (8-Bit Integer for Weights and Activations)

- **Memory Footprint:** 1 byte per parameter (~70 GB for 70B weights).
- **Throughput Impact:** 1.6x to 1.9x speedup on older Ampere (A100) and L4 GPUs that lack native FP8 hardware support.
- **Accuracy Profile:** Preserves high accuracy once activation outliers are mathematically migrated into weights offline via SmoothQuant calibration to prevent integer clipping.

### 4. INT4 AWQ / GPTQ (W4A16 — 4-Bit Weights, 16-Bit Activations)

- **Memory Footprint:** 0.5 bytes per parameter (~35 GB, fitting a 70B model onto a single 48 GB or 80 GB GPU).
- **Throughput Impact:** 2.2x to 2.7x faster decode at low batch sizes because only 4-bit weights traverse the HBM bus before dequantizing to `FP16` in on-chip registers.
- **Accuracy Profile:** Drops only 1%–2% on general multiple-choice trivia (`MMLU`), yet degrades 3%–10%+ on code generation, long Chain-of-Thought math/logic, and strict JSON tool-schema adherence—especially on densely pre-trained modern models (`15T+` training tokens) and compact models under 14B parameters.

### 5. FP4 (Blackwell Native 4-Bit Floating Point)

- **Memory Footprint & Mechanics:** Matches `INT4` at 0.5 bytes per parameter (~35 GB for 70B), but uses block-level micro-scaling and native 4-bit floating-point Tensor Cores (`NVFP4` on Blackwell) to capture weight and activation outliers far more cleanly than uniform 4-bit integers.
- **Production Trade-off:** Unlocks higher-concurrency arithmetic efficiency beyond `W4A16`, but 4-bit precision still narrows dynamic range on tight syntactic tasks. Validate on your own tool-calling eval suite and prefer QAT checkpoints for compact production agents.

> **Benchmark Trap:** A 4-bit checkpoint showing only a 1%–2% dip on `MMLU` can still suffer a 3%–10%+ failure rate on strict JSON tool arguments and multi-step agent trajectories. Never promote 4-bit models without running your domain tool-calling Golden Evaluation Set.

## 3. Three Key Architectural Decisions

Selecting a serving precision requires evaluating concurrency, context length, and training budget together:

- **Weight-Only (`W4A16`) vs. Weight-and-Activation (`W8A8`):** Choose `W4A16` (AWQ) when constrained by total GPU VRAM capacity or serving low-concurrency traffic where HBM weight reads dominate. Choose `W8A8` (`FP8`) for high-concurrency continuous batching on Hopper/Blackwell GPUs where both HBM bandwidth and Tensor Core FLOPs run hot and tool-calling reliability cannot slip.
- **KV-Cache Quantization (`FP8 KV-Cache`):** On long-context agent sessions (32K to 128K+ tokens), dynamic KV-cache tensors consume more HBM than the model weights themselves. Enabling `FP8` KV-cache quantization in `vLLM` or `TensorRT-LLM` doubles concurrent session capacity before hitting preemption limits.
- **Post-Training Quantization (PTQ) vs. Quantization-Aware Training (QAT):** Calibration-only PTQ (`FP8` or `AWQ`) finishes in minutes and is plenty for 8-bit serving. When compressing compact agent models down to 4-bit (`INT4` / `FP4`), pair supervised fine-tuning with QAT (detailed in Part 20) to recover strict schema and reasoning reliability.

## Key Takeaways

- **Default to `FP8` (`W8A8`) on modern GPUs:** On Hopper and Blackwell hardware, `FP8` halves VRAM and delivers 1.8x–2.0x throughput with under 0.3%–0.5% accuracy variance across coding and JSON benchmarks.
- **Treat 4-bit (`AWQ` / `GPTQ` / `FP4`) as an eval-gated optimization:** General trivia scores hide 3%–10%+ regressions on strict tool schemas and compact models under 14B; pair 4-bit serving with QAT checkpoints and domain evals.
- **Quantize the KV-Cache on long-context agents:** At 32K–128K+ context lengths, enabling `FP8` KV-Cache in `vLLM` or `TensorRT-LLM` doubles concurrent session capacity before GPU memory preemption kicks in.

---

- **Previous:** Part 20: Model Specialization Flywheel — Distillation, LoRA, QLoRA & QAT Explained (Scheduled: 2027-02-08)
- **Next:** Part 22: KV-Cache Eviction & Tiered Offloading — PagedAttention, H2O & RadixAttention (Scheduled: 2027-02-15)
