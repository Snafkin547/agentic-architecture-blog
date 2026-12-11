---
title: "Part 2: Layer 1 Foundations — Why GPU Physics Dictates Agent Architecture"
description: "How Transformer memory scaling, attention heads, HBM bandwidth, and floating-point math shape every production AI agent."
series: "Production Agentic AI Architecture"
episode: 2
layer: "Layer 1: LLM & GPU Foundations"
tags: ["llm", "gpu", "ai", "architecture"]
published: true
scheduled_date: "2026-12-11"
---

> **Series:** *Production Agentic AI Architecture* — Part 2 of 27 (Layer 1: LLM & GPU Foundations)

Every latency cliff, context ceiling, and serving cost curve in a production AI agent originates inside Layer 1. Multi-turn agents repeatedly re-send tool schemas, retrieved documents, and growing action trajectories, hitting GPU High-Bandwidth Memory (HBM) and KV-cache limits far earlier than single-turn chat apps. Understanding model anatomy and hardware physics lets architects pick the right model family and serving topology before writing a single line of application code.

## Two Hardware Regimes Inside Every Inference Call

Transformer inference splits into two structurally distinct hardware phases with opposite bottlenecks:

- **Prefill (Compute-Bound):** Processes all input tokens in parallel during a single forward pass. High arithmetic intensity saturates GPU Tensor Cores and determines Time to First Token (`TTFT`).
- **Decode (HBM Memory-Bandwidth-Bound):** Streams active model weights and cached Key-Value (`K, V`) states across the GPU memory bus one generated token at a time. In low-batch decoding, GPU compute cores routinely sit 85%–99% idle while waiting for bytes from HBM, governing Time per Output Token (`TPOT`).

In a single-turn chat request, the prompt is short and the KV-cache stays small. In a 10-step agentic loop, every tool observation appends thousands of tokens to the trajectory, turning each decode step into a heavier HBM read across every Transformer layer.

> **Key Insight:** When an agent slows down as a session gets longer, the GPU is rarely out of compute FLOPs—it is starving on HBM memory bandwidth to stream model weights and an expanding KV-cache.

## The Six Layer 1 Building Blocks

Modern inference stacks attack the HBM wall, context scaling, and numerical variance across six tightly connected mechanisms:

| Module | Core Problem Addressed | Key Mechanisms | Where Covered |
| :--- | :--- | :--- | :--- |
| **LLM Architectures** | Perfect recall (`O(N)` memory) vs. constant-memory scaling | Transformer, Mamba SSM, Hybrid Mamba-Attention, Sparse MoE, Linear RNNs, dLLM | Part 3 |
| **Attention Anatomy** | Shrinking per-token KV-cache inside each Transformer block | MHA, MQA, GQA, DeepSeek MLA, Sliding Window Attention | Part 4 |
| **HBM Wall & Serving** | Eliminating 85%–99% GPU idle time during token generation | Continuous Batching, PagedAttention, Speculative Decoding, P/D Disaggregation | Part 5 |
| **Non-Determinism** | Output drift (~80 variants per 1,000 runs) even at `Temperature = 0` | IEEE 754 float non-associativity, dynamic batch reduction, `batch_invariant_ops` | Part 6 |
| **Quantization** | Cutting weight & KV bytes moved across the HBM bus | `BF16`, `FP8`, `INT8 SmoothQuant`, `INT4 AWQ/GPTQ` | Part 21 (Layer 4) |
| **KV-Cache Eviction** | Managing GPU HBM exhaustion across long multi-turn sessions | Attention Sinks, `StreamingLLM`, `H2O`, `SnapKV`, `RadixAttention` tiering | Part 22 (Layer 4) |

- **LLM Architectures:** Compares sequence-level model paradigms—Standard Transformers (`O(N)` KV-cache, 100% exact recall), Mamba / Selective State Space Models (`O(1)` flat memory, lossy exact copy), Hybrid Mamba-Attention stacks, Sparse Mixture-of-Experts (MoE), Linear RNNs, and Diffusion LLMs.
- **Attention Anatomy:** Zooms inside a single Transformer block (`RoPE → RMSNorm → Attention → FFN/MoE`) to show how competing attention designs—MHA, MQA, GQA, DeepSeek MLA, and Sliding Window Attention—shrink the KV-cache per token without sacrificing recall.
- **HBM Wall & Serving:** Explains why GPU compute cores sit 85%–99% idle during low-batch decoding and how serving engines overcome the memory bus via Continuous Batching, PagedAttention, Speculative Decoding, and Prefill-Decode Disaggregation.
- **Quantization:** Breaks down numerical precision formats (`BF16`, `FP8`, `INT8 SmoothQuant`, and `INT4 AWQ/GPTQ`), contrasting lossless 8-bit serving on Hopper/Blackwell GPUs against 4-bit accuracy trade-offs on strict tool calling and multi-step reasoning.
- **KV-Cache Eviction:** Covers runtime sequence and block management when GPU HBM fills up—why naive FIFO/LRU destroys output quality ("Attention Sinks"), how `StreamingLLM`, `H2O`, and `SnapKV` prune tokens, and how `RadixAttention` demotes cold prefixes across `HBM → CPU RAM → SSD`.
- **Non-Determinism:** Explains why `Temperature = 0` still yields ~80 completions per 1,000 runs due to IEEE 754 floating-point non-associativity under dynamic server batching, and why reliability must live in Layer 3 harnesses rather than bit-exact token expectations.

## How Layer 1 Shapes Upper-Layer Decisions

Hardware realities at Layer 1 directly dictate engineering choices across Layers 2 through 5:

- **Context hygiene (Layer 2):** Because standard attention KV-cache grows linearly per token and multi-turn prompt re-sends compound quadratically, pruning bloated tool outputs and compacting history is a memory-bandwidth requirement, not just a token-budget tip.
- **Deterministic wrappers (Layer 3):** Because dynamic server batching breaks bit-exact floating-point associativity even at `Temperature = 0`, safety and schema correctness cannot depend on frozen text outputs—they require constrained decoding and deterministic validation gates.
- **Serving & precision strategy (Layer 4):** Choosing an 8-bit `FP8` checkpoint or a Hybrid/MoE model cuts HBM bytes moved per token directly, often delivering larger latency and concurrency wins than application-level micro-optimizations.

## Key Takeaways

- **Agent bottlenecks start at the memory bus:** Autoregressive decoding streams weights and growing KV-caches from HBM on every token, leaving GPU compute cores 85%–99% idle at low batch sizes.
- **Six hardware levers define the performance envelope:** Sequence architecture, attention head compression, serving schedulers, quantization, KV eviction, and floating-point batch behavior jointly determine cost, latency, and recall.
- **Design upward from hardware physics:** Knowing which limits belong to GPU memory and IEEE 754 math prevents wasted effort trying to fix infrastructure constraints with prompt engineering.

---

**Previous:** Part 1: The 5-Layer Agentic Architecture Stack & Production Triage Guide (2026-12-11)
**Next:** Part 3: LLM Architectures Compared — Transformer vs. MoE vs. Mamba vs. Hybrid (2026-12-11)
