---
title: "Part 14: Multi-Agent Orchestration — 6 Frameworks Compared & 5 Production Principles"
description: "Comparing LangGraph, CrewAI, Microsoft Agent Framework, OpenAI Agents SDK, Google ADK, and Claude Agent SDK with 5 production rules."
series: "Production Agentic AI Architecture"
episode: 14
layer: "Layer 3: Harness & Control"
tags: ["ai", "multiagent", "architecture", "llm"]
published: false
scheduled_date: "2027-01-18"
---

> **Series:** *Production Agentic AI Architecture* — Part 14 of 27 (Layer 3: Harness & Control)

Connecting multiple agents in free-form conversation leads directly to infinite conversational loops, `O(N^2)` context explosion across turns, and unrecoverable mid-workflow crashes. Orchestration governs task decomposition, tool execution, failure recovery, shared checkpoints, and context handoffs. Picking the right orchestration mental model—and enforcing five deterministic production principles—separates reliable multi-agent systems from brittle demos.

## 1. Six Popular Agentic Orchestration Frameworks

Framework selection is less about feature checklists and more about matching your workload to the right control model: explicit state graph, role-based team, enterprise approval workflow, lightweight handoff runtime, deterministic-plus-dynamic hybrid, or single autonomous loop.

![Mental Model Comparison of 6 Agentic Orchestration Frameworks](/images/agentic/orchestration-6-frameworks.jpg)

| Framework | Design Model | Best-Fit Workload |
| :--- | :--- | :--- |
| LangGraph | Graph-Based | Stateful workflows requiring explicit branching and per-step checkpoints |
| CrewAI | Role-Based | Collaborative multi-role teams (research, analysis, writing, review) |
| Microsoft Agent Framework | Workflow-Based | Enterprise approval processes with native HITL pause/resume |
| OpenAI Agents SDK | Agent-Based | Lightweight delegation via peer handoffs and Agent-as-a-Tool |
| Google ADK | Agent + Workflow Hybrid | Production multi-agent apps mixing deterministic graphs with dynamic routing |
| Claude Agent SDK | Agent-Loop Based | Autonomous tool-heavy coding and investigative tasks inside one loop |

Each framework optimizes around a distinct execution primitive:

- **1. LangGraph (Graph-Based — Best for Stateful Workflows):** Models execution as explicit graph nodes and conditional edges (`Node A -> Route? -> Node B -> End`), reading and writing to a shared state object with a durable checkpoint saved after every step.
- **2. CrewAI (Role-Based — Best for Collaborative Agent Teams):** Assigns each agent a persona, role, and goal—for example, a `Manager` delegating sequentially or hierarchically across `Researcher -> Analyst -> Writer -> Report` and reviewing the deliverable.
- **3. Microsoft Agent Framework (Workflow-Based — Best for Enterprise Approvals):** Represents organizational processes as conditional graphs (`Validate -> Approved?`) with built-in checkpoints and native Human-in-the-Loop (HITL) pauses before sensitive actions (`Charge -> Notify` or `Escalate`).
- **4. OpenAI Agents SDK (Agent-Based — Best for Lightweight Delegation & Handoffs):** Provides an LLM-driven runtime built around two primitives: Handoff (`Triage` transfers full conversation ownership to a `Billing` or `Support` agent) and Agent-as-a-Tool (`Orchestrator` invokes a sub-agent like a function call while retaining control).
- **5. Google ADK (Agent + Workflow Hybrid — Best for Production Multi-Agent Apps):** Combines deterministic workflow orchestrators (`SequentialAgent`, `ParallelAgent`, `LoopAgent`) with dynamic `Root Agent` task splitting, specialist sub-agent assignment (`Flight`, `Hotel`, `Activity`), and result merging.
- **6. Claude Agent SDK (Agent-Loop Based — Best for Autonomous Tool-Heavy Tasks):** Eliminates a separate graph layer; orchestration runs inside one autonomous agent loop (`Gather context -> Take action -> Verify work -> Result`), invoking tools and sub-agents iteratively until completion.

## 2. Five Core Production Orchestration Principles

Regardless of which framework you adopt, five architectural rules govern cost, tail latency, and fault tolerance in production.

![Core Multi-Agent Orchestration Patterns in Production](/images/agentic/orchestration-production-patterns.jpg)

### 1. Use Deterministic Workflows (`Sequential` / `Parallel` / `Loop`) When the Order Is Known

Whenever the execution sequence is known upfront, hardcode the workflow graph (such as ADK `SequentialAgent` or `ParallelAgent`) instead of paying an LLM orchestrator to decide what happens next.

- **Impact:** Eliminates one full LLM routing call per transition, removes routing hallucinations, and enables concurrent fan-out—running `Flight`, `Hotel`, and `Activity` searches in parallel completes in 1x wall-clock latency rather than 3x.

### 2. Prefer `Agent-as-a-Tool` Over Peer Handoffs for Context Isolation

Forwarding an entire 100K-token conversation history to every specialist agent explodes input token costs and degrades reasoning precision. Instead, invoke specialist sub-agents as tools with one clear role, 5–10 focused tools, and a scoped task brief.

- **How it works:** The sub-agent executes its internal tool calls inside a disposable context window and returns only a concise verified summary to the root orchestrator.
- **When to use Peer Handoffs:** Reserve full ownership transfer for permanent domain transitions, such as handing a customer off from general triage into a multi-turn billing dispute.

### 3. Bound Every Evaluator-Optimizer Loop (`LoopAgent`)

Pair a fast generator agent (`Gemini Flash`) with a deterministic verifier—such as a unit test runner, SQL `EXPLAIN` check, or rubric judge—and enforce a strict `max_iterations = 3` cap in code so stubborn edge cases cannot trigger runaway token loops.

### 4. Checkpoint State for Human-in-the-Loop (HITL) Pauses

Persist `session.state` and the event log after every node transition. If Step 4 of 5 times out or pauses waiting for human sign-off (`refund > $500`), the runtime resumes cleanly from Checkpoint #3 without re-executing or re-billing Steps 1–3.

### 5. Standardize Protocols (`MCP` for Tools, `A2A` for Agents)

Large organizations inevitably end up running multiple agent frameworks across teams. Decouple integration boundaries using two open protocols:

- **Tools and data sources (`MCP`):** Standardize external tool and database connectivity via Model Context Protocol.
- **Cross-agent delegation (`A2A`):** Use Agent2Agent Protocol—governed through Google Cloud Agent Registry and Agent Gateway—so an ADK orchestrator can safely delegate tasks to remote LangGraph or CrewAI agents across team boundaries.

## References

- ByteByteGo — 6 Popular Agentic Orchestration Frameworks
- Google Cloud Agent Development Kit (ADK) Documentation

## Key Takeaways

- **Match the framework to your determinism spectrum:** Choose between Graph-Based (LangGraph), Role-Based (CrewAI), Enterprise Workflow (Microsoft Agent Framework), Lightweight Agent (OpenAI Agents SDK), Hybrid (Google ADK), and Autonomous Loop (Claude Agent SDK) based on how much control code must hold.
- **Hardcode known paths and isolate sub-agent context:** Use `Sequential`/`Parallel` graphs for fixed flows and `Agent-as-a-Tool` with disposable sub-agent contexts instead of passing 100K-token histories around.
- **Bound loops, checkpoint transitions, and standardize protocols:** Cap critic loops (`max_iterations = 3`), persist state at every node for HITL resume, and separate tool access (`MCP`) from cross-agent delegation (`A2A`).

---

- **Previous:** Part 13: Production LLM Error Handling — Fast-Fail Deadlines, Full Jitter & 3-Tier Failover (Scheduled: 2027-01-15)
- **Next:** Part 15: LLM Security & Guardrails — Threat Model, RAG Poisoning & The Lethal Trifecta (Scheduled: 2027-01-22)
