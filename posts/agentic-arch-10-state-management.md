---
title: "Part 10: Agent State Management — Memory vs. State, 3 Planes, 4 Scopes & 5 Patterns"
description: "Why chat history fails as an application database, how deterministic code owns State containers while LLMs fill values, and 5 failure-proof patterns."
series: "Production Agentic AI Architecture"
episode: 10
layer: "Layer 2: Knowledge, Context & State"
tags: ["ai", "architecture", "cloud", "engineering"]
published: false
scheduled_date: "2027-01-04"
---

> **Series:** *Production Agentic AI Architecture* — Part 10 of 27 (Layer 2: Knowledge, Context & State)

The leading cause of brittle, expensive multi-turn agents is using raw LLM chat history as the application database. Asking the LLM to infer approval flags, order IDs, or current workflow steps from conversational prose breaks the moment context compaction runs or parallel branches execute.

Production agents draw a strict boundary between probabilistic Memory and deterministic State, putting application code in 100% control of State containers, scopes, and persistence.

## 1. Memory vs. State — And Who Controls Each?

Memory (covered in Part 9) and State solve completely different problems and must never be conflated:

- **Memory (Probabilistic Knowledge):** Fuzzy, natural-language facts and preferences (such as "prefers concise Japanese replies" or "production workloads require the Tokyo region (asia-northeast1)") that help the LLM reason better. Extracted and updated asynchronously via semantic memory services such as Vertex AI Memory Bank.
- **State (Deterministic App Data):** Exact operational variables and workflow progress (such as `order_id="ORD-888"`, `budget_jpy=85000`, `approved=false`, `step="approval_waiting"`) that must never be corrupted or guessed.

The non-negotiable ownership rule is Code vs. LLM separation: deterministic application code (Tools, Callbacks, and `output_key` paired with `output_schema`) owns 100% of State container classification, scope routing, and database writes. The LLM proposes structured values or tool arguments; it never guesses which State bucket to mutate.

| Dimension | Memory (Long-Term Knowledge) | State (Operational App Data) |
| :--- | :--- | :--- |
| Data Nature | Probabilistic, natural-language facts and preferences | Deterministic, typed operational variables |
| Examples | "Prefers concise Japanese replies", "production workloads require the Tokyo region (asia-northeast1)" | `order_id="ORD-888"`, `budget_jpy=85000`, `approved=false` |
| Who Classifies & Writes | Async LLM extraction (`GenerateMemories`) or `CreateMemory` | 100% deterministic app code (Tools, Callbacks, `output_key`) |
| Primary Store | Vertex AI Memory Bank / Vector or Graph DB | `VertexAiSessionService` / Spanner / AlloyDB / Postgres |
| Tolerance for Ambiguity | Tolerated (retrieved as reasoning hints) | Zero (corruption causes workflow failure) |

## 2. Three Storage Planes & Four ADK State Scopes

A resilient agent splits operational data into three dedicated storage planes and tags State keys with explicit lifetime prefixes so temporary scratch data never pollutes user profiles.

![Agent State Management showing the three storage planes for a Business Trip Agent and the four ADK state scopes](/images/agentic/state-planes-and-scopes.jpg)

### Three Storage Planes (Example: Business Trip Agent)

- **1. Structured State (`session.state`):** Exact key-value variables (`step="approval"`, `flight_id`, `approved=false`) persisted in `VertexAiSessionService` or `DatabaseSessionService` (Spanner, AlloyDB, Postgres). Inject only the specific `{keys}` needed by the active agent's prompt template.
- **2. Event & Turn History (`session.events`):** Chronological chat messages (`"Book Osaka"` → `"NH101?"`) and tool-call logs stored in the Session Service. Because operational variables live separately in `session.state`, turn history can be safely compacted via sliding-window summaries as conversations grow.
- **3. Binary & Large Payloads (`Artifacts`):** PDFs (`receipt.pdf`), images, CSVs, and tool JSON responses over 10 KB (such as a 500-row JSON dump) stored as versioned blobs in `GcsArtifactService` (`gs://...`). Store only the filename and version pointer in `session.state`, never raw bytes.

### Four State Scopes (ADK Prefixes — Shortest to Widest Lifetime)

- **`temp:key` (Single-Turn Ephemeral):** Exists only for the current turn and is wiped automatically without touching the database (for example, `temp:raw_search_hits` or per-turn OAuth tokens in `temp:auth_token`).
- **`key` (No Prefix — Session Scope):** Lives for one conversation thread per `session_id` (for example, `current_stage="checkout"`, `current_step`, `sql_draft`).
- **`user:key` (Cross-Session User Scope):** Persists across all sessions for that authenticated `user_id` (for example, `user:locale="ja-JP"`, `user:default_airport="HND"`).
- **`app:key` (Global Application Scope):** Shared globally across every user of the app (for example, `app:policy_version="v4.2"`).

## 3. Five Production State Management Patterns

Each pattern below prevents a specific production failure in multi-step or multi-agent workflows: broken handoffs, race overwrites, unrecoverable partial failures, idle compute bills, and trapped user insights.

![Five production state management patterns: Typed Handoff, Parallel Isolation, Time-Travel Rewind, Zero-Compute Pause, and Graduate to Memory Bank](/images/agentic/state-five-patterns.jpg)

### 1. Typed Agent-to-Agent Handoffs (`output_key`)

- **Problem:** Passing data between agents as free-form prose breaks downstream parsing ("telephone game" drift).
- **Solution:** Configure Agent 1 with `output_key="extracted_order"` paired with `output_schema`; the ADK runner saves the validated JSON directly to `session.state["extracted_order"]`, and Agent 2 reads `{extracted_order}` cleanly with zero regex parsing.

### 2. Concurrency Isolation in Parallel Fan-Out (`ParallelAgent`)

- **Problem:** Multiple sub-agents running simultaneously share the same `session.state` and overwrite each other if they write to the same key.
- **Solution:** Assign each parallel branch its own distinct `output_key` (`flight_options`, `hotel_options`, `weather_forecast`) and merge results in a downstream aggregator step.

### 3. Event-Sourced Deltas & Time-Travel Rewind (`rewind_async`)

- **Problem:** Silently mutating external variables leaves no clean way to undo partial side effects when Step 4 fails or the user cancels.
- **Solution:** Commit every state update as an atomic `state_delta` attached to its `invocation_id`; call `runner.rewind_async(...)` to roll both `session.state` and artifacts cleanly back to Step 3 (like `git revert`).

### 4. Zero-Compute Pause & Resume for Human Approvals (HITL)

- **Problem:** Keeping an agent worker alive in memory while waiting 24 hours for a manager's approval wastes CPU/GPU budget and breaks on pod restarts.
- **Solution:** Because `session.state` and `session.events` persist to DB with idempotency keys after every step (preventing duplicate side effects on retry), the worker exits immediately ($0 compute while waiting) and resumes seamlessly from the saved `session_id` when the approval webhook fires.

### 5. Graduating Session State to Long-Term Memory Bank

- **Problem:** `session.state` holds task-specific operational variables, not reusable cross-session wisdom—leaving valuable user preferences trapped inside old sessions.
- **Solution:** At session end (`after_agent_callback`), call `callback_context.add_session_to_memory()` so Vertex AI Memory Bank asynchronously distills durable preferences and facts into Tier 3 Long-Term Memory for future conversations.

## Key Takeaways

- Separate probabilistic Memory from deterministic State, and enforce 100% code ownership (Tools, Callbacks, `output_key` + `output_schema`) over State schemas, scopes, and writes.
- Split operational data across `session.state` (exact variables), `session.events` (compactable timeline), and `Artifacts` (GCS blobs over 10 KB referenced by pointer), scoped cleanly via `temp:`, session, `user:`, and `app:` prefixes.
- Build resilient multi-agent workflows by combining typed `output_key` handoffs, isolated parallel keys, `rewind_async` rollbacks, zero-compute HITL pause/resume, and `add_session_to_memory()` graduation.

---

- **Previous (2027-01-01):** Part 9: Context Engineering & 4-Tier Agent Memory — 4 Patterns to Stop Context Rot
- **Next (2027-01-08):** Part 11: Layer 3 Overview — Wrapping Stochastic LLMs in Deterministic Software
