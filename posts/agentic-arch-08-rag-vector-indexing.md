---
title: "Part 8: Vector Indexing & Compression in RAG — HNSW, IVF-PQ, ScaNN, DiskANN, SQ8/PQ/BQ"
description: "An intuitive breakdown of the 5 core vector indexing algorithms, 4x–32x vector quantization, and Hybrid BM25 + RRF + Reranker pipelines."
series: "Production Agentic AI Architecture"
episode: 8
layer: "Layer 2: Knowledge, Context & State"
tags: ["rag", "vectorsearch", "llm", "ai"]
published: false
scheduled_date: "2026-12-28"
---

> **Series:** *Production Agentic AI Architecture* — Part 8 of 27 (Layer 2: Knowledge, Context & State)

Production RAG fails at scale for two predictable reasons: choosing a vector index that blows past your RAM budget or latency SLO as the corpus grows, and relying on dense embeddings alone so exact part numbers, error codes, and identifiers get missed.

Matching the right ANN index, vector compression scheme, and Hybrid Search pipeline solves both failure modes without sacrificing Recall@K.

## 1. The Indexing Trilemma: Speed vs. Memory vs. Accuracy

Every retrieval index balances three competing constraints:

- **Query Speed:** Tail latency (ms) and throughput (QPS).
- **Memory Footprint:** How much of the index must live in expensive RAM versus NVMe SSD.
- **Accuracy (Recall@K):** How reliably the index returns the true nearest neighbors.

Your optimal design depends on corpus size, update frequency, and interactive latency targets.

## 2. Core Vector Indexing Algorithms

Vector indexes evolved as a chain of fixes—moving from exact brute-force scans to in-RAM graphs, clustered compression, directional quantization, and NVMe block layouts.

![Comparison of core vector indexing algorithms: HNSW multi-layer graph, IVF-PQ cluster districts, ScaNN anisotropic compression, and DiskANN SSD 4KB blocks](/images/agentic/vector-indexing-algorithms-comparison.jpg)

### 1. Flat Index (Exact k-NN Scan)

- **Mechanism:** Compares the query vector against every vector in the database using an `O(N)` full scan.
- **Trade-off:** Delivers 100% exact recall with baseline (`1x`) memory usage, but latency degrades rapidly above ~50K–100K vectors.
- **Use Case:** Tiny corpora or ground-truth evaluation benchmarks for measuring approximate recall.

### 2. HNSW (Hierarchical Navigable Small World — Multi-Layer Highway Graph)

- **Mechanism:** Fixes Flat Index's `O(N)` scan by linking nearby vectors into a multi-layered proximity graph held entirely in RAM—jumping across wide regions on sparse top Express Layers and stepping through local neighbors on the bottom Local Layer.
- **Trade-off:** Delivers sub-5 ms latency and 95%–99% recall, but storing all graph links consumes `1.5x–2x` extra RAM, and frequent deletes or updates require periodic graph compaction.
- **Use Case:** Real-time interactive agents under 10 million vectors that fit comfortably in RAM.

### 3. IVF / IVF-PQ (Inverted File Index — District Clustering + Code Compression)

- **Mechanism:** Fixes HNSW's memory-heavy graph links by partitioning the vector space into "districts" (Voronoi cells via k-means) and storing only each district's center point (Centroid). At query time, it searches only the closest `nprobe` districts (skipping ~95%+ of the database). Pairing with Product Quantization (`PQ`) compresses full 1536-dim vectors into short codebook IDs, shrinking RAM by `3x–10x`.
- **Trade-off:** Cuts RAM to `0.1x–0.3x`, but introduces the "district-border problem" (Border Miss Risk): a query near a cluster boundary can miss the true nearest neighbor sitting just across the border unless `nprobe` is raised (trading speed for recall). Coarse PQ rounding also slightly blurs Top-K ranking.
- **Use Case:** Memory-constrained workloads (tens of millions to ~100M vectors) where minimizing RAM cost outweighs squeezing out the final 2%–3% of recall.

### 4. ScaNN (Scalable Nearest Neighbors / Tree-AH — Google Research)

- **Mechanism:** Powers Vertex AI Vector Search and AlloyDB (`scann`). Built on the same partition-tree and compression foundation as IVF-PQ, it fixes PQ's ranking degradation through Anisotropic Vector Quantization. In inner-product similarity search, sideways (perpendicular) rounding error barely affects Top-K rank, whereas error along the vector direction (parallel) scrambles the Top-5 results. ScaNN heavily penalizes parallel error while tolerating sideways error.
- **Trade-off:** Achieves `2x–3x` higher QPS than standard IVF-PQ at 95%–98% recall with moderate memory usage, though index build tuning is slightly more involved than basic IVF.
- **Use Case:** Production enterprise RAG at 10M–500M+ vectors requiring both high QPS and 95%–98% recall (the default choice on Vertex AI Vector Search and AlloyDB).

### 5. DiskANN / Vamana (RAM Navigation Map + NVMe SSD 4KB Blocks)

- **Mechanism:** Fixes billion-scale RAM limits without triggering slow random SSD storms. It keeps only a tiny PQ-compressed navigation map in RAM (cutting RAM by 80%–90%), while packing each full-precision vector together with its neighbor list inside a single 4 KB-aligned NVMe SSD block in a flat graph with long-range jump edges (`Vamana`). Search navigates close in RAM, then reads full vectors and neighbors from SSD in just 1–2 hops.
- **Trade-off:** Slashes RAM infrastructure cost by 80%–90% at billion-vector scale in exchange for `10–30 ms` NVMe SSD read latency (slower than pure-RAM HNSW, but vastly cheaper).
- **Use Case:** Massive 100M to multi-billion vector corpora (enterprise-wide document archives, global e-commerce catalogs) where 10–30 ms latency is acceptable to cut memory cost by ~90%.

| Algorithm | RAM Footprint | Latency / QPS | Recall | Target Scale |
| :--- | :--- | :--- | :--- | :--- |
| Flat Index | Baseline (`1x`) | `O(N)` (slow >50K–100K) | 100% exact | <50K / benchmarks |
| HNSW | High (`1.5x–2x`) | <5 ms | 95%–99% | <10M vectors |
| IVF / IVF-PQ | Very low (`0.1x–0.3x`) | Medium (drops as `nprobe` rises) | Lower near borders | 10M–100M vectors |
| ScaNN (Tree-AH) | Moderate | 2x–3x QPS vs. IVF-PQ | 95%–98% | 10M–500M+ vectors |
| DiskANN / Vamana | Minimal (-80% to -90% RAM) | 10–30 ms (1–2 NVMe hops) | High (full SSD vectors) | 100M–multi-billion |

## 3. Vector Compression Inside the Index

A single 1536-dimensional FP32 embedding consumes `6,144 bytes` (~6 KB), meaning 10 million document chunks require `60 GB` of RAM before adding graph links. Production engines compress vectors in RAM and pair coarse search with two-stage full-precision rescoring.

Watch how all three quantization schemes transform the exact same FP32 vector snippet `[ +0.7219, -0.3412, +0.0891, -0.8840, +0.5102, +0.1290, -0.6011, +0.4430 ... ]` (first four values rounded in the diagram: `[+0.72, -0.34, +0.09, -0.88]`):

![Vector compression comparison showing SQ8, PQ, and BQ transforming the same FP32 vector snippet with 4x to 32x RAM savings](/images/agentic/vector-compression-sq-pq-bq.jpg)

### 1. Scalar Quantization (SQ8: FP32 → INT8 — Rounding onto a 256-Tick Ruler)

- **Mechanism:** Maps each float independently onto 256 evenly spaced 1-byte integer ticks (-128 to +127), turning `[ +0.7219, -0.3412, +0.0891, -0.8840 ... ]` into `[ 92, -44, 11, -113 ... ]`.
- **Memory & Trade-off:** Shrinks `6,144 bytes` → `1,536 bytes` (exact `4x` smaller; `60 GB → 15 GB`) with under 1% recall loss, zero offline training, and instant live inserts—making it the safe default for most production indexes. Savings cap out at 4x.

### 2. Product Quantization (PQ — Slicing into Chunks & Storing Dictionary IDs)

- **Mechanism:** Chops the 1536-dim vector into slices (such as 96 sub-vectors of 16 floats), learns a 256-pattern k-means codebook per slice, and stores only 1-byte pattern IDs (`[0.72, -0.34, 0.09, -0.88] | [0.51, 0.13, -0.60, 0.44]` → `[ Pattern #42 | Pattern #187 ]`). At query time, distances to the 256 patterns are precomputed once so scanning millions of chunks becomes fast table lookups and additions.
- **Memory & Trade-off:** Shrinks `6,144 bytes` → `96–384 bytes` (`16x–64x` smaller; `60 GB → 1–4 GB`, ~2 GB at 32x), powering IVF-PQ, ScaNN, and DiskANN. Requires offline codebook training, can drift as data distributions shift, and coarse rounding blurs Top-K rank unless paired with ScaNN's directional penalty or rescoring.

### 3. Binary Quantization (BQ: 1 Bit per Dimension — Keeping Only the + / - Sign)

- **Mechanism:** Discards exact magnitudes and keeps only whether each value is positive (`1`) or negative (`0`), turning `[ +0.72, -0.34, +0.09, -0.88, +0.51, +0.13, -0.60, +0.44 ]` into `1 0 1 0 1 1 0 1`. Distance becomes bitwise `XOR` (marking differing signs) plus native CPU `POPCNT` (counting mismatches), comparing 64 dimensions in ~2 CPU cycles.
- **Memory & Two-Stage Rescoring:** Shrinks `6,144 bytes` → `192 bytes` (exact `32x` smaller; `60 GB → 1.9 GB`) with zero codebook training. Because 1-bit scores lose fine ranking order on their own, Stage 1 oversamples 4x candidates (such as Top 40 in under 1 ms in RAM), and Stage 2 loads original FP32 or SQ8 vectors from disk for only those 40 items to rescore the true Top 10 (recovering over 95% recall). Works best on high-dimensional embeddings (1024–1536+ dims) and degrades on small 256–384-dim vectors.

## 4. Beyond Dense Vectors: Hybrid Search & Ingested vs. Federated RAG

Even with an optimal vector index and compression scheme, dense vector retrieval alone fails on exact-match enterprise queries.

![Production Hybrid RAG pipeline combining parallel Dense Vector ANN and Sparse BM25/SPLADE search, RRF fusion, and Cross-Encoder Reranking](/images/agentic/hybrid-rag-pipeline.jpg)

### Hybrid Search (Dense Vector + Sparse BM25/SPLADE + RRF + Cross-Encoder)

- **Why Dense Alone Fails:** Dense embeddings match semantic synonyms (`"car"` matches `"automobile"`), yet routinely miss exact product part numbers (`SKU-9941-B`), error codes, and internal function names or IDs.
- **Standard Production Pipeline:** Run Dense Vector ANN search (HNSW or ScaNN returning Top 50) and Sparse Lexical search (`BM25` or `SPLADE` returning Top 50) in parallel. Merge and deduplicate both ranked lists with Reciprocal Rank Fusion (`RRF`), then score the top 20–50 candidates pairwise through a Cross-Encoder Reranker (such as Vertex AI Ranking API) to inject only the final Top 5–8 chunks with citations into the LLM context.

### Ingested Index vs. Federated Search

- **Ingested Index (Pre-Indexed Data Store):** Parses sources such as GCS, BigQuery, or Confluence ahead of time using a Layout / OCR Parser (preserving tables and headings up to 500 pages) into a dedicated hybrid index. Best for deep technical PDFs and multi-hundred-page manuals.
- **Federated Search (Live Connector):** Queries the source's live index (such as Google Drive) at request time using the user's OAuth credentials without copying files. Automatically enforces live ACLs, while inheriting native source limits (such as Drive's 1 MB extracted text cap and 80-page PDF OCR limit).

## Key Takeaways

- Pick your vector index by scale and RAM budget: HNSW for <10M sub-5 ms workloads, ScaNN for 10M–500M+ high-QPS production RAG, and DiskANN when billion-scale corpora require 80%–90% RAM reduction at 10–30 ms NVMe latency.
- Default to `SQ8` (4x memory cut, <1% recall loss, zero training); step up to `PQ` or `BQ` (32x cut) paired with 4x oversampling and Two-Stage Rescoring when RAM dominates cost.
- Always pair dense ANN retrieval with sparse `BM25`/`SPLADE`, `RRF` fusion, and a Cross-Encoder Reranker to deliver Top 5–8 grounded chunks—and choose Ingested vs. Federated indexing based on document depth versus Live ACL requirements.

---

- **Previous (2026-12-25):** Part 7: Layer 2 Overview — Designing Knowledge, Memory & State Outside Stateless LLMs
- **Next (2027-01-01):** Part 9: Context Engineering & 4-Tier Agent Memory — 4 Patterns to Stop Context Rot
