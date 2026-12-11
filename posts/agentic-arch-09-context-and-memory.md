---
title: "Part 9: Context Engineering & 4-Tier Agent Memory — 4 Patterns to Stop Context Rot"
description: "How to keep the active LLM contents array slim with Progressive Disclosure, Artifact Offloading, Sliding-Window Compaction, and Sub-Agent Isolation."
series: "Production Agentic AI Architecture"
episode: 9
layer: "Layer 2: Knowledge, Context & State"
tags: ["ai", "llm", "architecture", "cloud"]
published: false
scheduled_date: "2027-01-01"
---

> **Series:** *Production Agentic AI Architecture* — Part 9 of 27 (Layer 2: Knowledge, Context & State)

Even with 1M–2M token context windows, dumping raw conversation history, 100 tool schemas, and 50 RAG chunks into a single prompt triggers Context Rot ("Lost in the Middle" attention dilution), quadratic `O(N²)` latency growth, and runaway token bills.

Context Engineering treats the LLM context window like scarce CPU L1 cache—curating only the minimum high-signal tokens required for the current step from structured external memory tiers.

## 1. Why Context Engineering Replaces "Prompt Engineering"

Single-turn QA focused on wording a static prompt. Multi-turn agents execute loops of tool calls where context snowballs every turn:

- **Context Rot (Attention Dilution):** Noisy logs and redundant tool definitions bury critical constraints in the middle of the prompt, causing missed instructions and tool-selection errors.
- **Quadratic Cost and Latency Growth:** Re-sending expanding history on every turn pushes prefill compute toward `O(N²)` and multiplies input token spend across the session.

Instead of treating the prompt window as a dumping ground, production agents assemble a minimal working set fresh on every API call.

## 2. The Four Tiers of Agent Context and Memory

Because an LLM is completely stateless (zero built-in memory), Tiers 2–4 live outside the model as external storage. On every turn, the harness curates only the smallest needed slice from Tiers 2–4 into Tier 1 (the active request payload) before invoking the model.

![Four-tier agent context and memory architecture feeding a minimal working set into the active LLM contents array](/images/agentic/four-tiers-context-memory.jpg)

### Tier 1: Working Context ("Work Desk" — 1 API Call, 4K–32K Tokens)

- **Backing Store:** Active LLM `contents` array—the actual JSON `contents: [...]` list (user turns, model replies, tool calls, and tool outputs) sent fresh on every API call and discarded once the response finishes.
- **What Belongs Here:** System instructions, current step brief, the last 3–5 raw turns, and the top 5 reranked RAG chunks or recalled memories.

### Tier 2: Session / Short-Term Memory ("Active Folder" — Single Task, Hours to Days)

- **Backing Store:** Vertex AI Session Service (`VertexAiSessionService`), Redis, or workspace scratch files.
- **What Belongs Here:** The full chronological raw event log for the active conversation, compacted summaries of older turns, and offloaded tool payload files.

### Tier 3: Episodic & Semantic Long-Term Memory ("Customer Profile" — Cross-Session, Months+)

- **Backing Store:** Vertex AI Memory Bank (`VertexAiMemoryBankService`) or a vector/graph database.
- **How Memory Bank Decides What to Keep:** Rather than storing raw chat logs, Memory Bank runs asynchronous LLM extraction and consolidation (`GenerateMemories`) to distill durable facts and overwrite stale or conflicting ones. Out of the box it tracks managed topics, and you can steer extraction via custom `memory_topics` rules ("telling"), few-shot `generate_memories_examples` ("showing"), or bypass LLM extraction entirely with direct `CreateMemory` writes.
- **What Belongs Here:** Distilled user preferences, past resolved incidents, and durable domain constraints retrieved semantically across future sessions.

### Tier 4: Procedural Memory ("Manual Shelf" — Versioned, Loaded On-Demand)

- **Backing Store:** Versioned `SKILL.md` files or a Prompt Registry.
- **What Belongs Here:** Operational runbooks and few-shot instructions loaded on demand only when the relevant skill is triggered.

| Tier | Metaphor & Lifespan | Backing Store | Contents |
| :--- | :--- | :--- | :--- |
| Tier 1: Working Context | Work Desk (1 API call, 4K–32K) | Active LLM `contents` array | Instructions, last 3–5 turns, top 5 RAG/memories |
| Tier 2: Session Memory | Active Folder (hours to days) | `VertexAiSessionService` / Redis / scratch | Full event log, turn summaries, offloaded payloads |
| Tier 3: Long-Term Memory | Customer Profile (months+) | `VertexAiMemoryBankService` / Vector-Graph DB | Distilled preferences, past incidents, constraints |
| Tier 4: Procedural Memory | Manual Shelf (versioned) | `SKILL.md` / Prompt Registry | On-demand operational runbooks and few-shot guides |

## 3. Four Production Context Engineering Patterns

All four patterns serve one objective: keep Tier 1 (the active `contents` array) slim so every turn stays accurate (no Context Rot) and affordable (no `O(N²)` token growth). Each pattern eliminates a distinct source of prompt bloat.

![Four production Context Engineering patterns: Progressive Disclosure, Artifact Offloading, Sliding-Window Compaction, and Sub-Agent Isolation](/images/agentic/four-context-engineering-patterns.jpg)

### 1. Progressive Disclosure (Just-in-Time Context Loading)

- **Problem:** Preloading every corporate SOP and all 80 MCP tool schemas on Turn 1 burns tens of thousands of tokens immediately and drives up tool-selection errors.
- **Point:** Put only a lightweight 1-line catalog (skill descriptions or table names) in the static prefix, and let the agent call a fast read tool (`load_skill`, `get_table_schema`) to pull full instructions for the 1 skill needed while skipping the remaining 79.

### 2. Artifact & Payload Offloading (Filesystem / URI Pointers)

- **Problem:** When a tool returns a 50 KB JSON blob or 500-line log file, leaving that raw payload inside the `contents` array forces you to re-pay for those noisy tokens on every subsequent turn.
- **Point:** Intercept large outputs in the harness, save the raw file to a scratch directory or GCS (`gs://.../result_01.json`), and inject only a 10-line summary plus the file path into the prompt.

### 3. Sliding-Window Compaction (Shrink the Middle, Protect the Cache)

- **Problem:** Long sessions overflow the working budget, yet blindly rewriting or summarizing the entire prompt mutates the leading prefix and destroys Prefix KV-cache hits (spiking both cost and latency).
- **Point:** Trigger compaction at a soft threshold (for example, 40,000 tokens): keep the frozen leading prefix (preserving KV-cache hits) and the last 4 raw turns untouched, while summarizing only the older middle turns into a structured `session_summary` block.

### 4. Sub-Agent Context Isolation (Sandbox Noisy Exploration)

- **Problem:** When the main agent searches 20 files, queries 5 tables, and retries failed commands in its own thread, 30,000 tokens of messy intermediate scratchpad pollute the parent context.
- **Point:** Delegate exploratory subtasks to an isolated sub-agent (Agent-as-a-Tool) with its own separate `contents` array; when finished, discard its 30,000-token scratchpad and return only a 300-token verified answer to the parent agent.

## Key Takeaways

- Treat Tier 1 (the active LLM `contents` array) like scarce CPU L1 cache (4K–32K tokens), assembling only the minimum high-signal slice from Session Memory, Long-Term Memory, and Procedural Skills on each call.
- Control Tier 3 memory quality in Vertex AI Memory Bank by combining asynchronous `GenerateMemories` consolidation with Managed Topics, custom `memory_topics` rules, `generate_memories_examples`, or direct `CreateMemory` writes.
- Prevent Context Rot and `O(N²)` spend systematically using Progressive Disclosure, Artifact Offloading, Prefix-preserving Sliding-Window Compaction, and Sub-Agent Isolation.

---

- **Previous (2026-12-28):** Part 8: Vector Indexing & Compression in RAG — HNSW, IVF-PQ, ScaNN, DiskANN, SQ8/PQ/BQ
- **Next (2027-01-04):** Part 10: Agent State Management — Memory vs. State, 3 Planes, 4 Scopes & 5 Patterns
