---
title: "Part 7: Layer 2 Overview — Designing Knowledge, Memory & State Outside Stateless LLMs"
description: "Separating external RAG corpora, active working context, long-term memory, and transactional workflow state."
series: "Production Agentic AI Architecture"
episode: 7
layer: "Layer 2: Knowledge, Context & State"
tags: ["ai", "rag", "llm", "architecture"]
published: false
scheduled_date: "2026-12-25"
---

> **Series:** *Production Agentic AI Architecture* — Part 7 of 27 (Layer 2: Knowledge, Context & State)

A foundation model has no built-in durable memory between API calls—it only sees the flat array of tokens assembled for the current turn. Treating the prompt window, a vector database, and an application database as interchangeable breaks production agents fast: stuffing megabytes of documents into a 1M-token prompt inflates latency and dilutes attention ("Lost-in-the-Middle"), while storing transactional workflow progress only inside chat history causes unrecoverable resets when a request times out.

Layer 2 solves this by keeping the LLM as a stateless reasoning core while separating external knowledge, working context, long-term memory, and execution state into purpose-built stores.

## 1. Architectural Principle: Keep the LLM Stateless, Manage Memory Deliberately

Production agent architectures separate information across four distinct mechanisms based on mutability, lifespan, and retrieval precision.

![Four-tier architecture separating Working Context, External Knowledge Base, Long-Term Agent Memory, and Transactional Execution State around a stateless LLM reasoning core](/images/agentic/four-tier-memory-state.jpg)

- **Active Working Context (Prompt Window):** Holds frozen system instructions, scoped tool schemas, the immediate user goal, and pruned recent observations for the current reasoning step. Bounded to high-signal tokens to optimize zero-hop reasoning and Prefix KV-Cache reuse.
- **External Knowledge Base (RAG & Hybrid Index):** Stores large, shared domain corpora (policies, manuals, codebases, tickets) outside the prompt and retrieves only the top reranked chunks per query via Hybrid Search (Vector ANN + Lexical BM25 + Reranker) or GraphRAG, enforcing live per-user ACL filtering.
- **Long-Term Agent Memory (Episodic & Semantic Store):** Extracts durable user preferences, past troubleshooting outcomes, and entity facts asynchronously across sessions so returning users do not repeat context without replaying thousands of old chat turns.
- **Transactional Execution State (Checkpoint & Business DB):** Persists exact workflow cursor position (`current_step`, `approved_flags`, `pending_approvals`, `idempotency_key`) in ACID or session databases (Spanner, AlloyDB, Firestore, `VertexAiSessionService`) after every tool call for deterministic crash recovery.

| Mechanism | Primary Data Held | Lifespan | Core Design Goal |
| :--- | :--- | :--- | :--- |
| Active Working Context | System instructions, recent observations, top chunks | Single API call | Zero-hop reasoning, Prefix KV-Cache reuse |
| External Knowledge Base | Policies, manuals, codebases, support tickets | Persistent (updated frequently) | Hybrid recall, live per-user ACLs, citations |
| Long-Term Agent Memory | User preferences, resolved incidents, entity facts | Cross-session (months+) | Async distillation, stale-fact overwrite |
| Transactional Execution State | `current_step`, `approved_flags`, `idempotency_key` | Workflow to permanent | ACID consistency, crash recovery, idempotency |

## 2. Quick Decision Guide: RAG vs. Long Context vs. Fine-Tuning

When deciding whether domain data belongs in RAG, a long context window, or model weights, split by update frequency, access control, and whether the goal is facts or behavior:

- **RAG & Hybrid Indexing:** Use whenever facts change frequently, strict per-user ACL filtering is mandatory (such as SharePoint or Google Drive permissions), the corpus exceeds ~50K tokens, or answers require verifiable source citations.
- **Long-Context Prompting (+ Explicit Context Caching):** Use when analyzing a single self-contained artifact set (such as an 80-page contract or a pinned codebase module) repeatedly across multiple questions within a known TTL window.
- **Fine-Tuning / Distillation (Layer 4):** Use strictly to teach behavioral style, output schemas, and domain reasoning patterns—never to bake volatile factual records that require updates or access control into model weights.

| Decision Axis | RAG & Hybrid Index | Long Context + Caching | Fine-Tuning / Distillation |
| :--- | :--- | :--- | :--- |
| Primary Goal | Retrieving large, changing facts | Deep multi-question analysis of one artifact set | Teaching style, schemas, and reasoning patterns |
| Update Speed | High (index update only) | High (cache refresh) | Low (retraining and redeployment) |
| Per-User ACL Enforcement | Strict at query time | Per-request assembly | Not possible (shared model weights) |
| Citation Verifiability | High (chunk-level provenance) | Medium to high (within loaded artifact) | Low (no verifiable source pointer) |
| Sweet Spot | Shared corpora over ~50K tokens | Single pinned document set within a TTL | Behavior optimization, not fact storage |

## 3. What We Deep-Dive Across Layer 2

The next three parts unpack how to implement each mechanism in production:

- **Part 8 (Vector Indexing & RAG):** The 5 core vector indexing algorithms (Flat, HNSW, IVF-PQ, ScaNN, DiskANN), 4x–64x vector quantization (SQ8, PQ, BQ), and Hybrid BM25 + RRF + Reranker pipelines.
- **Part 9 (Context Engineering & 4-Tier Memory):** Mapping the 4 memory tiers around the LLM `contents` array and applying 4 production patterns to stop Context Rot.
- **Part 10 (Agent State Management):** Drawing the ownership line between deterministic code and LLMs across 3 storage planes, 4 ADK scopes, and 5 failure-proof workflow patterns.

## Key Takeaways

- Keep the LLM stateless and separate Working Context, External Knowledge (RAG), Long-Term Memory, and Transactional State by mutability, lifespan, and retrieval precision.
- Route volatile or ACL-protected corpora above ~50K tokens to Hybrid RAG, pinned single-artifact analysis to Long Context with caching, and behavioral/schema consistency to Fine-Tuning.
- Never store workflow checkpoints or approval flags solely inside chat history; persist them to an ACID or session database after every tool call so crashes and timeouts recover cleanly.

---

- **Previous (2026-12-21):** Part 6: Why Temperature=0 Is Still Non-Deterministic in Production LLMs
- **Next (2026-12-28):** Part 8: Vector Indexing & Compression in RAG — HNSW, IVF-PQ, ScaNN, DiskANN, SQ8/PQ/BQ
