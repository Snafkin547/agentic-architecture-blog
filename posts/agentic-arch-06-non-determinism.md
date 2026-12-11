---
title: "Part 6: Why Temperature=0 Is Still Non-Deterministic in Production LLMs"
description: "How IEEE 754 floating-point non-associativity and dynamic server batching create ~80 phrasing variants at T=0—and how harnesses handle it."
series: "Production Agentic AI Architecture"
episode: 6
layer: "Layer 1: LLM & GPU Foundations"
tags: ["llm", "gpu", "ai", "engineering"]
published: false
scheduled_date: "2026-12-21"
---

> **Series:** *Production Agentic AI Architecture* — Part 6 of 27 (Layer 1: LLM & GPU Foundations)

Setting `Temperature = 0` (`top_k = 1`, fixed `seed`) switches an LLM sampler from probability sampling to greedy `argmax`, always picking the single highest-scoring token. Yet sending the exact same prompt 1,000 times at `Temperature = 0` to a frontier LLM API still produces roughly 80 different completions. This drift is not a sampler bug—it is the direct interaction between IEEE 754 floating-point non-associativity and dynamic server-side batching, and it proves why production reliability must live in deterministic Layer 3 harnesses rather than bit-exact token expectations.

## Two Root Causes Behind `Temperature = 0` Drift

Output variance at `Temperature = 0` stems from two interacting factors—one fixed in silicon, the other a deliberate serving throughput trade-off:

- **Factor 1 — Hardware (Unchangeable):** IEEE 754 floating-point addition on GPUs is non-associative, so `(a + b) + c` does not always equal `a + (b + c)`.
- **Factor 2 — GPU Kernels (Fixable at a Speed Cost):** Dynamic continuous batching changes how many requests execute together every millisecond, which changes the reduction order GPU kernels use to sum partial products.

## Factor 1: IEEE 754 Floating-Point Non-Associativity

In pure arithmetic, `(a + b) + c = a + (b + c)`. In `FP16` and `BF16`—which carry only 7 to 10 bits of mantissa precision—addition order dictates where rounding truncates low-order bits:

```text
(1.0 + 0.00001) - 1.0  =  0.0      # 0.00001 rounds off when added to 1.0
1.0 + (0.00001 - 1.0)  =  0.00001  # precision preserved when grouped differently
```

Whenever a GPU sums thousands of partial dot products along a different reduction tree, intermediate rounding drops different low-order bits and nudges the final output logit by roughly `10⁻⁶`.

## Factor 2: Myth vs. Reality of GPU Nondeterminism

Engineers frequently misdiagnose why the reduction tree changes across identical API calls:

- **The Common Myth (Thread Concurrency & `atomicAdd`):** Many teams assume CUDA threads inside a single forward pass finish in random race order. That is false: standard LLM inference kernels (`MatMul`, `FlashAttention`, `RMSNorm`) avoid non-deterministic `atomicAdd`. Executing the exact same request at `Batch Size = 1` on a dedicated GPU is 100% bit-for-bit deterministic across every run.
- **The Production Reality (Dynamic Batching Breaks Batch Invariance):** Under continuous batching, your request might run alone in a batch of size `B = 1` at `10:00:01` and share a batch of `B = 37` with concurrent tenants at `10:00:02`. To keep Tensor Cores saturated, three core kernels switch their parallel split and reduction trees based on batch size `B`:

1. **Matrix Multiplication (`Split-K`):** At small batch sizes (`B = 1`), the GPU splits the inner dimension `K` across idle threadblocks and reduces partial tiles at the end. At larger batch sizes (`B = 37`), each threadblock computes a full tile without splitting `K`, producing a different addition tree.
2. **FlashAttention (`Split-KV`):** On long prompts at small batch sizes, `FlashAttention` partitions the KV-cache across multiple warps and merges partial softmax scaling factors in a batch-dependent order.
3. **RMSNorm:** Layer normalization changes how threads partition and sum squares across warps depending on batch occupancy.

## The Butterfly Effect: How `10⁻⁶` Flips Greedy `argmax`

A `10⁻⁶` logit shift leaves wide margins untouched—when Token A scores `14.2` and Token B scores `11.8`, greedy `argmax` chooses Token A every time.

Roughly once every 200 to 500 tokens, however, the top two candidates sit in a near tie:

```text
Token #18 candidates:
  "Quick" -> logit 12.400001
  "Hi"    -> logit 12.400000

A 2 × 10⁻⁶ shift from running in batch B = 37 instead of B = 1 flips the winner:
  Token #18 changes from "Quick" -> "Hi"
  Autoregressive Decode feeds "Hi" into Token #19 -> entire downstream trajectory diverges
```

Because autoregressive decoding conditions every subsequent token on all previously emitted tokens, flipping a single borderline word at Token #18 branches the rest of the completion into a different phrasing trajectory.

> **Key Insight:** `Temperature = 0` removes sampling randomness, not floating-point batch variance. Over a 500-token response, a single near-tied logit is enough to branch the remaining text.

## Batch-Invariant Kernels vs. Managed API Throughput

As documented in [Thinking Machines Lab — Defeating Nondeterminism in LLM Inference](https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/), achieving 100% bit-exact determinism (1,000 runs at `T = 0` yielding 1 identical completion) requires batch-invariant kernels (`batch_invariant_ops`):

- **How `batch_invariant_ops` Works:** Forces `RMSNorm`, `MatMul`, and `FlashAttention` to use a fixed reduction tile size regardless of batch size `B`, disabling adaptive `Split-K` and dynamic `Split-KV`.
- **Why Managed APIs Trade Determinism for Speed:** Disabling adaptive `Split-K` and `Split-KV` leaves GPU cores underutilized at small and medium batch sizes, causing a 20%–40% throughput drop (higher latency and serving cost) and conflicting with multi-tenant Sparse MoE routing.

## Controlling Variance Across Cloud Deployment Tiers

Your control over determinism depends on how close your deployment sits to the GPU kernel stack:

| Deployment Tier | Batch Invariance Control | Practical Mitigation Strategy |
| :--- | :--- | :--- |
| **Managed APIs (Gemini API / Vertex AI)** | Not user-configurable (optimized for shared throughput) | Shrink variance with `temperature = 0`, `seed`, `response_schema` constrained decoding, and a Layer 3 Agent Harness verifier |
| **Managed Agent SaaS (Gemini Enterprise)** | Abstracted behind managed platform | Ground outputs via connected Data Stores, citation verification, and deterministic ADK workflow steps |
| **Self-Hosted GPU (`vLLM` on GKE / GCE)** | Full kernel and scheduler control | Enable `batch_invariant_ops` in custom Triton kernels, or pin `--max-num-seqs=1` when bit-exact reproducibility is mandatory |

## Key Takeaways

- **`Temperature = 0` is not bit-exact on multi-tenant APIs:** IEEE 754 rounding (`FP16`/`BF16`) combined with batch-dependent `Split-K`, `Split-KV`, and `RMSNorm` reductions produces ~80 completion variants per 1,000 identical calls.
- **Bit-exactness costs 20%–40% throughput:** Batch-invariant kernels solve the root cause cleanly on self-hosted clusters, but managed cloud APIs prioritize dynamic batch utilization and lower per-token latency.
- **Engineer for semantic determinism in Layer 3:** Lock outputs with `response_schema` constrained decoding and deterministic validation gates so harmless phrasing variance never breaks downstream code or tool execution.

---

**Previous:** Part 5: The LLM Inference Bottleneck — Prefill vs. Decode and the HBM Wall (2026-12-18)
**Next:** Part 7: Layer 2 Overview — Designing Knowledge, Memory & State Outside Stateless LLMs (2026-12-25)
