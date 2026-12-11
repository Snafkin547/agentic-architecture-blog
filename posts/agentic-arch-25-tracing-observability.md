---
title: "Part 25: Tracing & Observability for AI Agents — 3-Tier OpenTelemetry Span Design"
description: "Instrumenting multi-step agent traces across LLM calls, tool executions, and sub-agent hops using OpenTelemetry GenAI Semantic Conventions."
series: "Production Agentic AI Architecture"
episode: 25
layer: "Layer 5: Agent Ops & Governance"
tags: ["opentelemetry", "observability", "ai", "devops"]
published: false
scheduled_date: "2027-02-26"
---

> **Series:** *Production Agentic AI Architecture* — Part 25 of 27 (Layer 5: Agent Ops & Governance)

Traditional microservices APM tracks deterministic HTTP status codes and database latency. In an agentic workload, an HTTP `200 OK` response frequently masks a silent failure: the model hallucinates a tool argument, loops four times on a broken search query, burns 40,000 tokens, and hands the user a polite but wrong answer.

Debugging non-deterministic multi-step loops requires capturing two complementary views for every turn: the distributed execution tree (spans and latencies across every hop) and the full semantic payload (prompts, reasoning thoughts, tool arguments, and token economics).

## Three-Tier Google Cloud Agent Observability Architecture

Dumping megabytes of raw prompts and tool outputs directly into a distributed tracing backend hits span attribute byte limits, truncates critical context, and inflates storage costs. Production agent platforms separate telemetry across three specialized Google Cloud sinks correlated by `trace_id` and `span_id`.

![3-tier Google Cloud agent observability architecture and OpenTelemetry GenAI span hierarchy](/images/agentic/agent-observability-span-tree.jpg)

| Tier | Google Cloud Sink | Primary Role | Stored Data | Key Design Constraint |
|---|---|---|---|---|
| Tier 1 | Cloud Trace | Latency profiling & bottleneck localization | Lightweight IDs, model names, token counters only | Strict attribute byte limits (256 bytes to 1 KB) |
| Tier 2 | Cloud Logging & GCS | Root-cause debugging & compliance audit trail | Full untruncated prompts, thoughts, tool args, raw API payloads | Redact PII via Cloud DLP before persistence; link via `trace_id` |
| Tier 3 | BigQuery Agent Analytics | Token economics, FinOps & quality BI | Flattened turn-level and trajectory-level analytical rows | Scales across millions of turns for dashboards and Golden Dataset curation |

### Tier 1: Cloud Trace (OpenTelemetry Distributed Spans)

- **Purpose:** Tracks end-to-end execution latency, parent-child span hierarchy, and bottleneck localization across the orchestrator, LLM calls, and external tools.
- **What to Store:** Lightweight metadata attributes only, including `session.id`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cached_tokens`, and `tool.name`.
- **Constraint:** Cloud Trace attribute values enforce strict byte limits (256 bytes to 1 KB). Never write full system prompts, conversation transcripts, or raw tool outputs directly into span attributes.

### Tier 2: Cloud Logging & GCS (Full Semantic Payload Audit Trail)

- **Purpose:** Preserves the complete, untruncated text of system instructions, user inputs, model reasoning thoughts, tool arguments, and raw API responses for root-cause debugging and compliance audits.
- **What to Store:** Structured JSON log entries linked to Cloud Trace via exact `trace_id` and `span_id` pointers, with sensitive PII redacted through Cloud DLP before persistence.

### Tier 3: BigQuery Agent Analytics (Token Economics & Quality BI)

- **Purpose:** Aggregates millions of agent turns through Cloud Logging sinks or the ADK BigQuery Agent Analytics plugin to track cost-per-task, prompt cache hit rates, tool failure frequencies, and model router escalation ratios.
- **What to Store:** Flattened turn-level and trajectory-level analytical rows structured for FinOps dashboards and automated Golden Dataset curation.

## Canonical OpenTelemetry (`gen_ai.*`) Span Hierarchy

Instrument every user turn as a single root trace broken down into standardized nested child spans following OpenTelemetry GenAI Semantic Conventions:

- **Root Span (`invoke_agent`):** Captures the full end-to-end agent turn, tagged with `session.id`, `user.id`, total token cost, and final outcome status.
- **Child Span 1 (`retrieve_context`):** Measures vector or hybrid search latency, number of chunks returned, and top reranker similarity score.
- **Child Span 2 (`chat gemini-2.5-flash`):** Measures LLM Time-to-First-Token (TTFT), total decode time, input/output/cached token counts, and finish reason.
- **Child Span 3 (`execute_tool`):** Measures external API, MCP server, or database latency, retry count, and tool argument validation status.

Standardizing this span tree lets on-call engineers immediately distinguish a slow RAG retrieval step from an uncached LLM prefill stall or a flapping downstream MCP tool—without grepping unstructured application logs.

## Five Production Tracing Best Practices

- **Propagate `session_id` and `trace_id` Across Every Boundary:** Pass the W3C `traceparent` header into every downstream MCP server, Cloud Run microservice, and sub-agent. Multi-agent handoffs then appear on a single unified timeline instead of fragmented orphan traces.
- **Separate Latency Spans from Payload Logs:** Keep Cloud Trace spans fast and lightweight by attaching only IDs and numeric counters to spans while shipping heavy prompt and response JSON blobs asynchronously to Cloud Logging or GCS with matching `trace_id` pointers.
- **Track Time-to-First-Token (TTFT) Separately from Total Latency:** A 4-second LLM call with a 3.5-second TTFT points to a Prefill bottleneck caused by an uncached massive prompt, whereas a 0.3-second TTFT followed by a 3.7-second decode points to verbose output generation. Separating the two tells you immediately whether to apply Context Caching or tighten `max_output_tokens` and output formatting.
- **Redact PII Before Writing to Sinks:** Run deterministic regex filters and Cloud DLP inspection on user inputs and tool outputs before exporting logs to BigQuery so sensitive customer data never lands in downstream analytics or evaluation tables.
- **Sample Routine Traces, Keep 100% of Errors and Escalations:** At high traffic volume, sample 5% to 10% of successful fast-path turns for full payload logging to control storage costs. Always retain 100% of turns that trigger retries, guardrail blocks, router escalations, or negative user thumbs-down feedback so failure traces flow straight into regression evaluation.

## Key Takeaways

- **Split telemetry across three correlated sinks:** Keep Cloud Trace strictly for lightweight spans under the 256-byte to 1 KB attribute limit, store DLP-redacted full payloads in Cloud Logging and GCS, and aggregate millions of turns in BigQuery Agent Analytics via `trace_id`.
- **Measure TTFT separately from decode latency:** Breaking `chat` spans into TTFT vs. decode time immediately separates Prefill cache-miss problems from runaway generation verbosity.
- **Use selective 100% retention to power evaluation:** Sampling 5%–10% of healthy fast-path payloads curbs logging bills while keeping 100% of errors, retries, guardrail blocks, and thumbs-down events fuels automated regression datasets.

---

- **Previous:** *Part 24: Layer 5 Overview — Agent Ops, Observability & FinOps Governance*
- **Next:** *Part 26: Evaluating AI Agents in Production — Trajectories, LLM-as-a-Judge & CI Gates*
