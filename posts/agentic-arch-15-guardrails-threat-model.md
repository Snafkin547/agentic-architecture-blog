---
title: "Part 15: LLM Security & Guardrails — Threat Model, RAG Poisoning & The Lethal Trifecta"
description: "Why broken instruction/data boundaries enable RAG Poisoning and Indirect Prompt Injection—and how 3-stage deterministic gates break the Lethal Trifecta."
series: "Production Agentic AI Architecture"
episode: 15
layer: "Layer 3: Harness & Control"
tags: ["security", "llm", "ai", "rag"]
published: false
scheduled_date: "2027-01-22"
---

> **Series:** *Production Agentic AI Architecture* — Part 15 of 27 (Layer 3: Harness & Control)

Traditional software strictly separates commands from data—parameterized SQL queries ensure user strings never execute as database statements. An LLM has no native trust boundary: system instructions, user messages, retrieved RAG chunks, and tool outputs all enter as one flat token sequence. Because untrusted text can masquerade as executable instructions, prompt-only rules ("Never reveal secrets") always fail under attack; production security requires deterministic gates outside the model.

## 1. Root Cause & The Full LLM Threat Model

Securing production agents requires mapping five distinct attack surfaces—spanning direct user input, retrieved corpora, model internals, runtime tool execution, and the upstream AI supply chain.

![Full LLM Security Threat Model and The Lethal Trifecta](/images/agentic/llm-full-threat-model.jpg)

### 1. Input Threats (User -> Model)

- **Direct Prompt Injection & Jailbreaks:** Attackers craft adversarial prompts to override system policies or bypass safety boundaries.
- **Denial of Wallet (Unbounded Consumption):** Attackers submit oversized contexts or trigger recursive reasoning loops to exhaust token quotas and inflate API bills.

### 2. Retrieval Threats (RAG & External Data)

- **RAG Poisoning:** Attackers plant malicious passages inside wikis, tickets, or shared corpora indexed into the vector database. Research (*PoisonedRAG*) demonstrates that injecting as few as 5 poisoned documents into a million-document corpus can hijack ~90% of targeted answers.
- **Indirect Prompt Injection (IPI):** Hidden instructions embedded inside an ordinary incoming email, web page, or shared document hijack the agent as soon as it reads them. In *EchoLeak* (CVE-2025-32711), an unread-style email silently coerced an assistant into reading private internal files and exfiltrating them with zero user clicks.

### 3. Model-Level Threats

- **System Prompt & Training Data Leakage:** Adversarial probing extracts confidential business instructions, proprietary rubric logic, or memorized training records. While frontier model providers largely bound weight theft and training-data extraction, application-layer leakage remains a primary production risk.

### 4. Agent Execution Threats — "The Lethal Trifecta"

Real-world agent breaches occur when a single agent holds three capabilities at the same time:

1. **Access to private data:** Internal databases, email inboxes, or private source code.
2. **Exposure to untrusted content:** External web pages, incoming emails, or uploaded documents.
3. **An external action channel:** Email sending, webhooks, shell commands, or external API writes.

Once all three legs converge, an indirect prompt injection can silently read private data and push it out through an authorized tool. Securing the agent requires breaking at least one leg—or gating every external action behind deterministic controls outside the LLM.

### 5. Supply Chain Threats

- **Poisoned Models, Adapters & Rogue MCP Servers:** Malicious open-weight checkpoints (such as pickle payloads on public model hubs), tampered LoRA adapters, or unvetted third-party MCP tool servers can plant backdoors or exfiltrate credentials before inference even starts.

## 2. Three-Stage Defense-in-Depth Topology

No single filter or safety prompt is bulletproof. Production agents treat the LLM itself as an untrusted core and enforce deterministic guardrails outside the model across three runtime stages—backed by upstream ingestion and supply-chain controls.

![Three-Stage Defense-in-Depth Guardrails Topology Outside the LLM](/images/agentic/guardrails-three-stage-defense.jpg)

### Stage 1: Input & Retrieval Gate (Pre-Inference)

- **Target:** User prompts, uploaded files, and every retrieved RAG chunk, email body, or web snippet before tokens enter the LLM.
- **Controls:** Run Google Cloud Model Armor (`sanitizeUserPrompt`) to block prompt injections and jailbreaks, apply Cloud Sensitive Data Protection (SDP / DLP) to redact PII and secrets prior to inference, and wrap external content in explicit data delimiters (Spotlighting, such as `<untrusted_document_content>...</untrusted_document_content>`) so the model separates data from instructions.

### Stage 2: Runtime Tool Gate (In-Loop — Breaks the Lethal Trifecta)

- **Target:** Every proposed `tool_call(name, args)` before execution.
- **Controls:** Enforce deterministic business-policy rules in code (for example, `refund_amount <= $500`), propagate end-user OAuth On-Behalf-Of (OBO) credentials instead of a shared admin Service Account (preventing Confused Deputy escalation), and pause for Human-in-the-Loop (HITL) approval before external sends (`send_email`, `post_webhook`, `share_file`) or destructive writes.

### Stage 3: Output Gate (Post-Inference)

- **Target:** The final LLM response before it reaches the user or downstream systems.
- **Controls:** Run Model Armor (`sanitizeModelResponse`) to intercept leaked secrets or unsafe text, verify factual alignment via Vertex AI Groundedness checks against retrieved source chunks, and enforce strict JSON `response_schema` validation.

## 3. Hardening RAG & the AI Supply Chain

Runtime gates protect live turns, but upstream data and artifact hygiene stop poisoned inputs from entering the system in the first place.

### Defending Against RAG Poisoning

- **Ingestion Provenance & Write ACLs:** Restrict who can write to indexed corpora, scan documents during ingestion for hidden prompt-injection patterns or invisible text, and stamp every chunk with source trust level and live per-user ACL metadata.
- **Cross-Document Consensus & Grounding:** Restrict high-stakes policy answers to verified internal Knowledge Bases—isolating trusted internal KBs from untrusted external web or email inputs so poisoned external text cannot overwrite authoritative policy answers.

### Defending the AI Supply Chain

- **Vetted Model & MCP Registries:** Pull models strictly from trusted providers or signed registries—avoiding unverified pickle weights in favor of `safetensors`—and route all MCP tool integrations through an enterprise Agent Registry and Agent Gateway with allowlisted servers, pinned versions, and per-tool scopes.

## References

- [ByteByteGo — LLM Security Basics: The Full Threat Model](https://blog.bytebytego.com/p/llm-security-basics-the-full-threat)

## Key Takeaways

- **Prompts are not a security boundary:** Because LLMs mix instructions and data in one flat token stream, attacks like RAG Poisoning (5 poisoned docs hijacking ~90% of targeted answers) and zero-click Indirect Prompt Injection (*EchoLeak*) reliably bypass prompt-only defenses.
- **Break the Lethal Trifecta outside the model:** Whenever private data, untrusted content, and external actions coexist, enforce three deterministic runtime gates—Pre-Inference (Model Armor / SDP / Spotlighting), Runtime Tool Gate (policy code / user OBO OAuth / HITL), and Post-Inference (Groundedness / schema validation).
- **Lock down ingestion and supply chains:** Runtime filters must be backed by RAG write ACLs, ingestion injection scans, `safetensors`/signed model sourcing, and allowlisted MCP registries.

---

- **Previous:** Part 14: Multi-Agent Orchestration — 6 Frameworks Compared & 5 Production Principles (Scheduled: 2027-01-18)
- **Next:** Part 16: Enterprise MCP Architecture — Central Governance & Domain Micro-Servers (Scheduled: 2027-01-25)
