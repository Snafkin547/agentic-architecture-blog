---
title: "Part 22: KV-Cache Eviction & Tiered Offloading — PagedAttention, H2O & RadixAttention"
description: "Visualizing how FIFO, StreamingLLM, H2O, SnapKV, and RadixAttention manage GPU memory limits during long multi-turn agent sessions."
series: "Production Agentic AI Architecture"
episode: 22
layer: "Layer 4: Optimization"
tags: ["llm", "gpu", "performance", "ai"]
published: false
scheduled_date: "2027-02-15"
---

> **Series:** *Production Agentic AI Architecture* — Part 22 of 27 (Layer 4: Optimization)

As a multi-turn agent loop grows, the KV-Cache—the GPU's working memory of every past token—expands until GPU HBM hits 100% and crashes with Out-of-Memory (OOM). Serving engines solve this either by dropping less-useful prompt spans (Token Eviction) or by moving idle memory intact to CPU RAM and SSD (Lossless Block Offloading). Knowing exactly what each eviction algorithm deletes—and when you must refuse to drop a single word—prevents silent fact amnesia in production agents.

## 1. Two Strategies When GPU HBM Fills Up

When concurrent long sessions exhaust GPU memory, inference engines face a binary trade-off between speed and completeness:

- **Option 1 — Drop Parts of the Past Sentence (Token Eviction):** Permanently deletes lower-value prompt spans from GPU memory. Keeps memory flat and fast, but risks losing critical facts if the wrong span is evicted.
- **Option 2 — Move Idle Memory to CPU RAM / SSD (Lossless Block Offloading):** Retains 100% of every prompt without deleting a single word by moving paused sessions off GPU HBM and reloading them in milliseconds when resumed.

## 2. Token Eviction: Which Part of the Sentence Gets Dropped?

Track how four Token Eviction algorithms evolve over one continuous prompt:

> `You are a support bot. My order #888888 arrived yesterday, ... [long chat] ... please check my order.`

Each method exists specifically to fix what broke in the previous one.

![KV-Cache token eviction strategies compared across one continuous prompt](/images/agentic/token-eviction-sentence-spans.jpg)

| Method | Kept Spans | What It Fixed vs. Previous Method | Remaining Limitation / Best Fit |
| :--- | :--- | :--- | :--- |
| 1. Naive FIFO / Sliding Window | Newest tail words only | Caps memory by dropping oldest words first | Drops Attention Sinks -> gibberish collapse + loses `#888888` |
| 2. StreamingLLM | First 4–16 words + tail | Pins opening Attention Sinks for stable `O(1)` fluency | Still drops entire middle (`#888888` gone); live streams only |
| 3. H2O (Heavy-Hitter Oracle) | Start + high-attention keywords + tail | Preserves key IDs/numbers (`#888888`) in ~20% memory | Evicts before future questions (`yesterday` already gone) |
| 4. SnapKV & PyramidKV | Start + question-relevant middle + tail | Inspects tail question after Prefill before evicting | Cuts decode RAM 50%–80% for single-turn RAG; cannot recover spans on new turns |

### 1. Naive FIFO / Sliding Window (Drop Oldest Words from the Start)

- **What It Tries to Do:** Deletes the oldest words from the front whenever new tokens arrive so memory stays capped.
- **What Gets Dropped:** `You are a support bot. My order #888888 arrived yesterday, ... please check my order.` → `....(dropped).... please check my order.`
- **Why It Fails:** Two failures hit at once—the order ID `#888888` disappears, and deleting the opening tokens (`You are a...`), which act as mathematical "Attention Sinks" absorbing excess `softmax` weight, collapses the model's math into unreadable gibberish.

### 2. StreamingLLM (Retain the Very Beginning)

- **What Problem It Fixes:** Prevents the gibberish collapse by permanently pinning the first 4–16 tokens ("Attention Sinks") alongside the newest tail window, dropping everything in between.
- **What Gets Dropped:** `You are a support bot. My order #888888 arrived yesterday, ... please check my order.` → `You are a support bot. ....(dropped).... please check my order.`
- **Result & What Still Breaks:** Output fluency stays stable indefinitely in flat `O(1)` memory, but the entire middle vanishes—`#888888` is gone, forcing the bot to ask for the order number again. Suitable only for continuous live voice or chat streams where older facts no longer matter.

### 3. H2O — Heavy-Hitter Oracle (Keep High-Score Keywords)

- **What Problem It Fixes:** Instead of blindly discarding the entire middle, H2O tracks which middle tokens accumulate high attention scores ("Heavy Hitters" such as IDs, names, and numbers) and keeps them while dropping filler chat.
- **What Gets Dropped:** `You are a support bot. My order #888888 arrived yesterday, ... please check my order.` → `You are a support bot. ..(dropped).. #888888 ..(dropped).. please check my order.`
- **Result & What Still Breaks:** Retains key identifiers like `#888888` in roughly 20% of original memory. Because importance is judged before future questions arrive, if the user later asks `"When did it arrive?"`, the word `yesterday` was already evicted when it looked unimportant.

### 4. SnapKV & PyramidKV (Fix Premature Dropping by Reading the Question First)

- **What Problem It Fixes:** Reads the entire prompt once during Prefill, inspects the final question at the tail (`please check when my order arrived`) to identify exactly which middle spans it attends back to, and keeps only those spans during Decode (`PyramidKV` further allocates wider memory budgets to lower layers and narrower budgets to upper layers).
- **What Gets Dropped:** `You are a support bot. My order #888888 arrived yesterday, ... please check when my order arrived.` → `You are a support bot. ..(dropped).. #888888 arrived yesterday ..(dropped).. please check when my order arrived.`
- **Result & Limitation:** Cuts answer-generation memory by 50%–80% with near-zero accuracy loss on the active question—ideal for single-turn long-context RAG. Still cannot recover evicted spans if a subsequent turn pivots to an unrelated question.

## 3. Lossless Offloading: When You Cannot Drop Any Word at All

Enterprise multi-turn agents cannot risk silently dropping a customer parameter, policy clause, or prior tool output. Production serving stacks therefore avoid lossy eviction and keep 100% of prompt state intact by offloading idle KV blocks off GPU HBM.

### 1. PagedAttention Preemption (Pause & Swap When GPU Hits 100%)

When dozens of concurrent outputs grow simultaneously and exhaust free 16-token KV pages at 100% GPU HBM, `vLLM` avoids crashing with OOM by preempting the lowest-priority sequence through one of two lossless paths:

![PagedAttention preemption flow comparing Recompute and CPU RAM Swap when GPU HBM is full](/images/agentic/paged-attention-preemption-flow.jpg)

- **Option A — Recompute (Discard & Re-Prefill):** Immediately frees the paused sequence's GPU KV pages, waits for HBM headroom, and rebuilds KV tensors via fast parallel Prefill. Best for short prompts or when the PCIe bus is saturated.
- **Option B — Swap (Evict to Host CPU RAM):** Copies KV pages over PCIe / NVLink to Host CPU DRAM, frees GPU HBM for active turns, and swaps pages back to resume Decode once headroom returns. Best for very long prompts where re-running Prefill is expensive.
- **Zero Data Loss:** Both paths guarantee not a single token is lost while completely preventing OOM crashes.

### 2. RadixAttention & Tiered Offloading (`GPU HBM → CPU RAM → SSD`)

When an agent pauses on a slow external API or waits 10 minutes for Human-in-the-Loop (HITL) approval, keeping its KV-cache pinned in scarce GPU HBM starves active sessions—while discarding it forces a costly `O(N^2)` re-prefill upon resumption.

![RadixAttention prefix tree and three-tier lossless KV offloading across HBM, CPU RAM, and SSD](/images/agentic/radix-prefix-tiered-offloading.jpg)

- **Shared Root Pinning via Radix Prefix Tree:** Engines such as `SGLang` organize prompts as a Radix Prefix Tree. The shared root prefix (`You are a support bot + MCP Tools`) stays permanently pinned in GPU HBM across all users while active sessions (Session A and B) decode at full speed.
- **Lossless Three-Tier Demotion & Millisecond Reload:** Idle session leaves (Session C waiting on a tool or HITL approval) demote via LRU down `Tier 1: GPU HBM → Tier 2: Host CPU DRAM → Tier 3: Local NVMe SSD` (using systems such as `LMCache` or Vertex AI Context Caching). When the user replies, KV blocks reload back into HBM in milliseconds—skipping full re-prefill and saving 75%–90% in input cost and 50%–80% in latency with zero dropped tokens.

## Key Takeaways

- **Token Eviction is an evolutionary trade-off, not a multi-turn cure:** StreamingLLM fixes Attention Sink collapse, H2O preserves high-attention IDs, and SnapKV/PyramidKV read the tail question first for single-turn RAG—but none can recover deleted spans when a follow-up turn asks a new question.
- **Use PagedAttention Preemption for lossless OOM protection:** When concurrent decodes hit 100% HBM, Recompute (short prompts) and CPU RAM Swap (long prompts) eliminate OOM crashes without dropping a single word.
- **Combine RadixAttention with tiered offloading for multi-turn agents:** Pin shared system and tool prefixes in GPU HBM while demoting paused session leaves to Host CPU DRAM and Local NVMe SSD for millisecond recovery and 75%–90% input cost savings.

---

- **Previous:** Part 21: LLM Quantization Explained — FP8, INT8, AWQ, GPTQ & FP4 Trade-offs (Scheduled: 2027-02-12)
- **Next:** Part 23: End-to-End Agent Loop Optimization — Harness, API Gateway & GPU Inference (Scheduled: 2027-02-19)
