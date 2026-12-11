---
title: "Part 4: Attention Anatomy — How MHA, GQA, and MLA Slash KV-Cache Memory"
description: "How modern attention head designs cut KV-cache memory by 8x–16x without sacrificing long-context reasoning quality."
series: "Production Agentic AI Architecture"
episode: 4
layer: "Layer 1: LLM & GPU Foundations"
tags: ["llm", "deeplearning", "ai", "performance"]
published: false
scheduled_date: "2026-12-14"
---

> **Series:** *Production Agentic AI Architecture* — Part 4 of 27 (Layer 1: LLM & GPU Foundations)

Standard Multi-Head Attention gives every query head its own private Key and Value cache in GPU HBM, causing memory consumption and bandwidth pressure to explode on long prompts or high-concurrency agent workloads. Nearly every modern attention design—from Multi-Query Attention to Grouped-Query Attention, DeepSeek's Multi-Head Latent Attention, and Sliding Window hybrids—solves one core problem: slashing per-token KV-cache memory by 4x–16x without degrading long-context reasoning or exact recall.

## Inside a Single Transformer Block

Every modern LLM stacks 32 to 120+ repeating blocks built around two distinct computation stages:

```text
Input + Position (RoPE)
  -> Pre-RMSNorm
  -> Attention Block (Token-to-Token Context Lookup; owns the dynamic KV-Cache in HBM)
  -> Pre-RMSNorm
  -> Feed-Forward / MoE Block (Static Factual & Procedural Knowledge Weights)
```

While the Feed-Forward network stores factual and procedural knowledge in static model weights, the Attention Block dynamically attends across earlier tokens in the prompt—and owns the growing KV-Cache in GPU memory. Because a single attention head can track only one relationship pattern at a time, the original Transformer split attention into dozens of parallel heads. Competing designs optimize how those heads store and share `K` and `V` tensors.

![Evolution of LLM Attention showing how Multi-Head, Multi-Query, Grouped-Query, and Multi-Head Latent Attention shrink HBM KV-Cache memory](/images/agentic/llm-attention-kv-cache-evolution.jpg)

## Comparing Six Attention Mechanisms

| Mechanism | Head / State Structure | KV-Cache Reduction vs. MHA | Recall & Reasoning Quality | Representative Models |
| :--- | :--- | :--- | :--- | :--- |
| **MHA** | `64 Q : 64 K : 64 V` | Baseline (`1x`) | 100% exact recall ceiling | GPT-3, Llama 1/2 |
| **MQA** | `64 Q : 1 K : 1 V` | `32x–64x` smaller | Noticeable drop on dense retrieval | PaLM, Falcon, StarCoder |
| **GQA** | `64 Q : 8 K : 8 V` | `4x–8x` smaller | Matches MHA almost identically | Llama 3/4, Qwen 2.5/3, Mistral, Gemma 2/3 |
| **MLA** | Low-rank latent `c_KV` + decoupled RoPE | `85%–93%` smaller (~7x–15x) | Matches or beats MHA | DeepSeek-V2, DeepSeek-V3, DeepSeek-R1 |
| **SWA + Global** | Local rolling buffer (e.g., 4K) + periodic Global | `4x–5x` smaller at 128K–1M | Strong; slight risk if global layers too sparse | Gemma 2/3 (`5:1`), Mistral, Llama 4 |
| **Linear / SSM** | Fixed `O(1)` recurrent state matrix (0 KV) | Eliminates KV-Cache | Lossy on verbatim copy; pair in Hybrids | Mamba-2, Gated DeltaNet (Qwen3-Next) |

### 1. Multi-Head Attention (MHA)

- **Representative Models:** Original Transformer, GPT-3, Llama 1/2.
- **Problem It Solves:** Single-head attention averages all contextual signals into one vector, making it hard to track syntax, pronoun references, code brackets, and domain facts simultaneously.
- **How It Works:** Splits Query (`Q`), Key (`K`), and Value (`V`) projections into `H` independent parallel heads (such as 64 `Q`, 64 `K`, and 64 `V` heads). Each head attends to a distinct semantic or syntactic pattern in parallel and saves its own private `K` and `V` vectors into the KV-Cache.
- **Pros:** Maximum representational richness and 100% exact in-context recall because every Query head has a dedicated Key/Value memory bank.
- **Cons:** Massive KV-Cache footprint (`2 × Layers × Heads × Head_Dim` per token). On long prompts or high user concurrency, streaming all 64 `K` and `V` heads across the GPU HBM bus on every generated token starves compute cores and caps batch size.

### 2. Multi-Query Attention (MQA)

- **Representative Models:** PaLM, Falcon, StarCoder.
- **Problem It Solves:** Eliminates MHA's KV-Cache memory-bandwidth bottleneck to unlock fast autoregressive decoding and large concurrent batch sizes.
- **How It Works:** Keeps all `H` separate Query heads (64 `Q` heads still ask 64 distinct questions), but forces every Query head in a layer to share one single Key head and one single Value head (`64 Q : 1 K : 1 V`).
- **Pros:** Shrinks KV-Cache size and HBM KV traffic by `32x–64x`, dramatically raising tokens-per-second throughput during Decode.
- **Cons:** Noticeable degradation in complex reasoning and dense retrieval quality—plus occasional training instability—because funneling all contextual keys and values through one head creates an information bottleneck.

### 3. Grouped-Query Attention (GQA)

- **Representative Models:** Llama 3/4, Qwen 2.5/3, Mistral, Gemma 2/3.
- **Problem It Solves:** Captures most of MQA's KV-Cache memory savings without MQA's reasoning accuracy loss.
- **How It Works:** Partitions the 64 Query heads into `G` small clusters (typically 8 groups of 8 Query heads), giving each cluster one shared Key head and one shared Value head (`64 Q : 8 K : 8 V`).
- **Pros:** Cuts KV-Cache memory and bandwidth by `4x–8x` over MHA while matching standard MHA accuracy almost identically, and shards cleanly across 4 or 8 GPUs under Tensor Parallelism.
- **Cons:** KV-Cache still grows linearly (`O(N)`) with prompt length. At 256K to 1M tokens, even an `8x` smaller cache still consumes tens of gigabytes of HBM per active session.

### 4. Multi-Head Latent Attention (MLA)

- **Representative Models:** DeepSeek-V2, DeepSeek-V3, DeepSeek-R1.
- **Problem It Solves:** Compresses the KV-Cache far beyond GQA while preserving full per-head expressiveness that matches or exceeds standard MHA.
- **How It Works:** Projects all Keys and Values down into a single compact low-rank latent vector (`c_KV`) before writing to the GPU KV-Cache. During inference, the up-projection matrices are mathematically absorbed into the Query and Output projections inside GPU compute cores, while a small decoupled vector carries Rotary Positional Embeddings (RoPE).
- **Pros:** Cuts KV-Cache memory by `85%–93%` relative to MHA while preserving multi-head reasoning quality—deliberately trading abundant GPU compute FLOPs to save scarce HBM memory bandwidth.
- **Cons:** Introduces extra matrix-projection compute per decode step and requires specialized fused inference kernels (such as FlashMLA) rather than standard off-the-shelf GQA kernels.

> **Key Insight:** Because Decode sits 85%–99% idle on compute cores waiting for HBM bytes, MLA's trade-off—spending extra on-chip compute to shrink KV transfers by ~90%—is a massive net win in production serving.

### 5. Sliding Window + Global Interleaved Attention (SWA)

- **Representative Models:** Gemma 2/3, Mistral, Llama 4.
- **Problem It Solves:** Caps both quadratic `O(N²)` Prefill compute explosions and unbounded KV-Cache growth on ultra-long prompts (128K to 1M+ tokens).
- **How It Works:** Restricts most layers to attend only within a fixed local rolling window of recent tokens (such as the last 4,096 tokens), while interleaving 1 full Global Attention layer every few layers (such as Gemma 3's `5 local : 1 global` ratio) to link distant sections of the prompt.
- **Pros:** Local layers keep a strictly bounded, constant-size KV-Cache regardless of prompt length, cutting long-context memory and Prefill latency by `4x–5x`.
- **Cons:** Local layers cannot connect distant paragraphs directly; if global layers are interleaved too sparsely, subtle multi-hop reasoning across opposite ends of a massive document can weaken slightly.

### 6. Linear Attention & Selective State Space Blocks

- **Representative Models:** Mamba-2, Gated DeltaNet (Qwen3-Next).
- **Problem It Solves:** Removes the growing token-level KV-Cache and quadratic `O(N²)` Prefill cost altogether by replacing pairwise token lookup with a fixed-size recurrent state.
- **How It Works:** Drops the `softmax(QKᵀ)` matrix so sequence updates fold into a fixed-size hidden state matrix via selective forget and write gates (`O(1)` state update per generated token, zero KV-Cache).
- **Pros:** Flat `O(1)` memory footprint from 1K to 1M tokens and linear `O(N)` Prefill scaling, enabling high concurrency on streaming workloads.
- **Cons:** Fixed-size state compression is lossy on exact verbatim string copying (UUIDs, SQL identifiers), which is why frontier hybrid models interleave 3 to 7 Linear/Mamba layers with 1 full GQA or MLA layer.

## Other Core Layer Building Blocks

Three non-attention components inside every block govern scaling, context length extension, and training stability:

- **Dense FFN vs. Sparse Mixture-of-Experts (MoE):** Replaces one giant Feed-Forward network with 64–256 smaller expert networks and routes each token to only 2–8 experts. Scales total model knowledge (such as 671B total parameters) while streaming only a small active slice (37B parameters) across HBM per token; the trade-off is high total VRAM capacity required to hold all experts in memory plus cross-GPU routing communication overhead.
- **Rotary Positional Embeddings (RoPE):** Injects word-order awareness by rotating Query and Key vectors at angles proportional to token position. Tracks relative distances cleanly with zero extra KV-Cache overhead, though extending beyond the pre-trained context window requires frequency rescaling (such as YaRN or LongRoPE) to prevent attention score decay.
- **Pre-RMSNorm:** Normalizes token activations using Root-Mean-Square statistics immediately before the Attention and FFN blocks. Prevents gradient explosion across 100+ layers while skipping mean-centering math for faster GPU kernels; very deep Pre-Norm stacks can dilute layer variance unless paired with careful initialization or QK-Norm.

## Key Takeaways

- **GQA is the standard default, while MLA pushes compression furthest:** GQA delivers a 4x–8x KV-cache cut with clean Tensor Parallel sharding, whereas MLA achieves 85%–93% compression by trading idle GPU FLOPs for HBM bandwidth.
- **Ultra-long contexts combine local bounds with periodic global checkpoints:** Sliding Window Attention (`5 local : 1 global`) and Hybrid Linear/SSM stacks break linear KV-cache scaling across 128K–1M token sessions without losing multi-hop recall.
- **Attention compression works orthogonally to MoE:** Pairing GQA or MLA with Sparse MoE shrinks both the dynamic KV-cache read and the static weight read on every generated token.

---

**Previous:** Part 3: LLM Architectures Compared — Transformer vs. MoE vs. Mamba vs. Hybrid (2026-12-11)
**Next:** Part 5: The LLM Inference Bottleneck — Prefill vs. Decode and the HBM Wall (2026-12-18)
