---
title: "Part 3: LLM Architectures Compared — Transformer vs. MoE vs. Mamba vs. Hybrid"
description: "Understanding KV-cache memory growth, Sparse MoE routing, constant-state Mamba SSMs, and hybrid models for long-context agents."
series: "Production Agentic AI Architecture"
episode: 3
layer: "Layer 1: LLM & GPU Foundations"
tags: ["llm", "ai", "machinelearning", "architecture"]
published: true
scheduled_date: "2026-12-11"
---

> **Series:** *Production Agentic AI Architecture* — Part 3 of 27 (Layer 1: LLM & GPU Foundations)

When an agent reads a 100,000-token document or executes a 20-step tool loop, it has to retain prior context inside finite GPU memory. Standard Transformers solve this by storing a verbatim lookup vector for every past token until GPU HBM runs out, whereas State Space Models compress history into a flat fixed-size state at the cost of exact verbatim recall. Every modern sequence architecture—and the rise of Hybrid and Sparse MoE models—is an engineering response to that exact memory-versus-recall trade-off.

## Core Trade-Off: Perfect Recall vs. The Memory Wall

Every sequence backbone chooses a different point on the spectrum between keeping raw token records and compressing state:

- **Keep every page open on the desk (Attention / Transformer):** Saves a verbatim lookup vector (the KV-Cache) for every past token. Delivers 100% exact recall (such as copying a 36-character UUID from 80 pages earlier), but memory grows linearly (`O(N)`) with prompt length until hitting the GPU HBM memory wall.
- **Keep a single running summary note (Mamba / State Space Models):** Compresses all prior tokens into one fixed-size hidden state (`O(1)` memory, zero KV-Cache). Memory stays flat whether the prompt is 100 tokens or 1,000,000 tokens, but fine-grained verbatim details blur over distance.

![Sequence Memory Trade-off comparing Standard Transformer O(N) KV-Cache, Mamba O(1) Selective SSM fixed hidden state, and Hybrid interleaved Mamba plus Attention architecture](/images/agentic/sequence-memory-tradeoff.jpg)

## The Big Three Sequence Architectures Compared

| Architecture | Representative Models | Prefill Compute | Decode / Step | Memory Footprint | Exact Recall |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Standard Transformer** | Gemini, Claude, GPT-4, Llama 3 | `O(N²)` | `O(N)` | `O(N)` KV-Cache | 100% gold standard |
| **Mamba (Selective SSM)** | Mamba-2, Codestral Mamba, Falcon Mamba | `O(N)` linear | `O(1)` constant | `O(1)` fixed state (0 KV) | Weak on dense exact copy |
| **Hybrid (Mamba + Attention)** | Jamba, Nemotron-H, Griffin, Zamba2, Bamba | Near-linear `O(N)` | Amortized `O(1)` + sparse `O(N)` | 7x–10x smaller KV-Cache | Near-100% at 2x–3x speed |

### 1. Attention Model (Standard Transformer)

Instead of compressing history, a Transformer stores two vectors per read token—a Key (`K`, what the token represents) and a Value (`V`, what content it carries)—in GPU HBM as the KV-Cache. When generating a new token, it creates a Query (`q`) and scans the entire KV-Cache (`softmax(QKᵀ / √dₖ)V`) for exact random-access lookup across any prior position.

```text
Phase 1: Prefill (all N input tokens in parallel — runs once)
  All Input Tokens -> Embed all
    -> [Across all Layers: Project Q, K, V -> Save all K, V to Cache -> Attention -> MLP]
    -> Predicts 1st New Token

Phase 2: Decode (1 token at a time — loops until completion)
  Newest Token -> Embed (1 token)
    -> [Across all Layers: Project q, k, v -> Append k, v to Cache
        -> Attention (q scans ALL past K, V in Cache) -> MLP]
    -> Predicts Next Token (fed back to start of Phase 2)
```

- **Why Decode Hits the Memory Wall:** To advance a single newest token through Phase 2, the GPU must drag every layer's projection weights, MLP weights, and the entire growing `K, V` cache across the HBM memory bus on every word.
- **Strengths:** Intact per-token `K, V` records deliver 100% random-access accuracy for exact citations, SQL column names, and strict tool-call arguments.
- **Achilles' Heel:** Doubling prompt length quadruples Prefill compute (`O(N²)`), and a 128K-token KV-Cache consumes tens of gigabytes of HBM per concurrent user.
- **Recommended Use Cases:** Complex multi-step tool calling, exact RAG citation extraction, SQL and code generation, and workflows that must copy exact UUIDs, identifiers, or verbatim quotes from long prompts.

### 2. Mamba Model (Mamba-1 / Mamba-2 — Selective State Space Models)

Rather than storing a growing `K, V` list, Mamba maintains one fixed-size hidden state tensor (`h`) and updates it recursively (`hₜ = Āₜhₜ₋₁ + B̄ₜxₜ`). Earlier RNNs failed on long context because they could not choose what to retain. Mamba introduces a Selective Gate: for each token, it dynamically decides whether to write high-signal facts into state (`order_id: 9481` -> write into `h`) or discard filler noise (`the`, `um` -> ignore and forget).

```text
Phase 1: Prefill (all N input tokens in parallel via GPU prefix scan — runs once)
  All Input Tokens -> Embed all
    -> [Across all Layers: Selective Gate filters tokens
        -> Parallel Scan compresses entire prompt into 1 Fixed State h -> MLP]
    -> Predicts 1st New Token (zero KV-Cache saved)

Phase 2: Decode (1 token at a time — O(1) constant time)
  Newest Token -> Embed (1 token)
    -> [Across all Layers: Update Fixed State h in-place (h_new = Ā·h_old + B̄·x) -> MLP]
    -> Predicts Next Token
```

- **Why Mamba Breaks the KV-Cache Wall:** Whether the prompt is 100 tokens or 1,000,000 tokens, the hidden state `h` stays the exact same compact size (around 16 MB), eliminating KV-cache streaming over HBM.
- **Strengths:** Delivers 5x higher Decode throughput on long sequences and large concurrent batches because per-user memory remains flat (`O(1)`).
- **Achilles' Heel:** Compressing a 100,000-token codebase into a single fixed-size state vector is like summarizing a 500-page book onto one index card—the model retains the gist, but struggles to copy an exact 36-character UUID or look up verbatim fields across distant pages.
- **Recommended Use Cases:** High-throughput streaming summarization, continuous log and event stream triage, and long-horizon background monitoring where flat `O(1)` memory and 3x–5x lower GPU serving cost matter more than verbatim string copying.

### 3. Hybrid Model (Mamba + Attention Interleaved)

Pure Transformers waste HBM keeping a full KV-Cache on every single layer (for example, all 64 layers), while pure Mamba loses exact recall because it has zero Attention layers. Hybrid models (AI21 Jamba, NVIDIA Nemotron-H, Google Griffin / RecurrentGemma, Zyphra Zamba2, IBM Bamba) stack mostly Mamba layers for zero-KV-cache sequence processing and interleave 1 full Self-Attention layer every 8 layers as an exact lookup bookmark.

```text
Input -> [7 Mamba Layers (O(1) fixed state, 0 KV-Cache)]
      -> [1 Full Attention Layer (saves KV-Cache for exact lookup)]
      -> Repeat across stack -> Output
```

- **Restores Exact Recall:** Just 1 Attention layer per 8 layers restores near-100% needle-in-a-haystack copy accuracy and reliable JSON tool calling.
- **Cuts KV-Cache HBM by 85%–90%:** Because 7 out of 8 layers store no KV-Cache, a 256K-token agent session consumes 8x less HBM memory and streams tokens 2x–3x faster than a standard Transformer.
- **Recommended Use Cases:** Long-context (128K–256K+) agentic loops, large-repository code analysis, and multi-document synthesis that require both exact JSON tool-calling fidelity and high-concurrency GPU efficiency.

> **Key Insight:** Sequence efficiency does not require giving up exact recall. Interleaving even 12%–15% full Attention layers inside an SSM stack captures most of Mamba's HBM savings while keeping Transformer-grade tool reliability.

## Four Other Architectures Worth Knowing

Beyond the core sequence backbone, four complementary designs shape modern production serving:

### 1. Sparse Mixture-of-Experts (MoE)

- **Representative Models:** Gemini 1.5 / 2.5, DeepSeek-V3, Qwen3-MoE, Mixtral.
- **Core Idea:** While Attention and Mamba control token-to-token mixing, MoE upgrades the MLP / Feed-Forward Network (`FFN`) inside each layer. Instead of activating 100% of one giant dense MLP on every word, MoE splits the MLP into 64–256 specialized expert sub-networks and uses a lightweight router to activate only 2 to 8 experts per token.
- **Why It Matters:** DeepSeek-V3 holds 671B total parameters of knowledge, yet streams only 37B active parameters per token across the HBM memory bus—delivering frontier intelligence at small-model latency and cost. MoE is orthogonal to Attention and Mamba and combines directly into Hybrid Mamba + Attention + MoE stacks (such as Jamba 1.5).
- **Recommended Use Cases:** Primary general-purpose production agents, orchestrators, and multi-domain reasoning workloads that need frontier breadth without the bandwidth penalty of a giant dense model.

### 2. Compressed-KV Attention (MLA & GQA)

- **Representative Models:** DeepSeek-V2 / V3 (MLA), Llama 3 (GQA).
- **Core Idea:** Preserves a 100% pure Transformer architecture while shrinking `K, V` vectors before caching them in HBM. Grouped-Query Attention (GQA) shares one Key/Value head across 4–8 Query heads (4x–8x smaller cache), whereas Multi-Head Latent Attention (MLA) compresses Keys and Values into a compact shared low-rank vector—cutting Transformer KV-Cache memory by 75%–93% while keeping 100% exact recall.
- **Recommended Use Cases:** Self-hosted high-concurrency enterprise RAG, multi-turn customer support agents, and long-session coding assistants where KV-Cache HBM capacity is the primary scaling limit.

### 3. Modern Linear RNNs (RWKV-7, xLSTM)

- **Core Idea:** Replaces the growing KV-Cache with a fixed-size `O(1)` matrix memory cell (`mLSTM` or linear token-shift) that trains in parallel (`O(N)`) and runs inference in constant memory with zero KV-Cache.
- **Recommended Use Cases:** On-device, mobile, IoT, and embedded robotics agents operating under strict RAM ceilings (under 4 GB) with continuous streaming inputs.

### 4. Diffusion Language Models (dLLM)

- **Representative Models:** Inception Mercury Coder, LLaDA.
- **Core Idea:** Autoregressive models (Attention, Mamba, Hybrid) must emit tokens one by one sequentially (`t → t+1 → t+2`). Diffusion LLMs initialize a block of 32–64 masked tokens and denoise the entire block in parallel over a few fast steps, reaching 1,000+ tokens/sec (5x–10x faster Decode).
- **Recommended Use Cases:** Sub-200ms IDE code autocomplete, whole-file diff and patch application, and real-time structured JSON template generation.

## Key Takeaways

- **Choose your sequence backbone by recall requirement:** Use pure Transformers (or Compressed-KV Transformers) when verbatim copying and strict tool arguments dominate; use pure Mamba only for streaming summarization or triage where flat `O(1)` memory beats exact string recall.
- **Hybrids and MoE decouple quality from HBM cost:** Interleaving 1 Attention layer per 7 Mamba layers cuts KV-cache by 85%–90%, while Sparse MoE lets a 671B-parameter model run at 37B active HBM bandwidth.
- **Match emerging paradigms to narrow latency niches:** Linear RNNs unlock sub-4 GB edge agents, and Diffusion LLMs target sub-200ms parallel block generation for code edits and structured templates.

---

**Previous:** Part 2: Layer 1 Foundations — Why GPU Physics Dictates Agent Architecture (2026-12-11)
**Next:** Part 4: Attention Anatomy — How MHA, GQA, and MLA Slash KV-Cache Memory (2026-12-14)
