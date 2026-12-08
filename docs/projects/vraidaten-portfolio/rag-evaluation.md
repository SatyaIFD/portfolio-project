# RAG Evaluation Harness & Production Baseline

- **Date:** 2026-12-08
- **Scope:** End-to-end retrieval, grounding, refusal, PII guard, and latency benchmarking for `vraidaten.com`
- **Harness:** `rag_pipeline/evaluate.py` (`make evaluate`) with golden dataset `rag_pipeline/eval_dataset.json` and 22 mocked unit tests in `tests/test_evaluate.py`

## Benchmark Architecture

- **Rate-Limit-Aware 10-Query Budget:** Sized to exercise the Cloudflare Worker `RATE_LIMITER` (`10 requests / 60s`) in a single pass with `1.5s` inter-request pacing (`RAG_REQUEST_DELAY_SECONDS=1.5`), avoiding `HTTP 429` bursts while testing every execution path.
- **Balanced Category Split:** `5` cross-document `in_domain` factual queries (`profile.md`, `Hurdle 021`, `ADR 006`), `3` `out_of_domain` refusal queries, and `2` synthetic `pii_blocked` queries (email and SSN patterns).
- **Two-Layer Deterministic Evaluation:**
  - **Retrieval Layer (`Recall@6`):** Queries the live Cloudflare Vectorize v2 index (`vraidaten-index`) using Workers AI `bge-small-en-v1.5` embeddings at the production `0.60` cosine similarity threshold and scores deduplicated `source_file` matches instead of brittle chunk IDs.
  - **Edge Serving Layer (`/api/chat`):** Calls live `https://vraidaten.com/api/chat` with `Origin: https://vraidaten.com` (passing Cloudflare Edge WAF rules), parses both OpenAI-compatible `chat.completion.chunk` and legacy Workers AI SSE payloads, and measures strict keyword grounding, refusal accuracy, PII blocking, and wall-clock latency.

## Measured Production Baseline (2026-12-08)

- **Mean Recall@6 (`in_domain`):** `1.0000` (`5 / 5` cross-document hits across `profile.md`, `Hurdle 021`, and `ADR 006`)
- **Keyword Hit Rate (`in_domain`):** `1.0000` (`5 / 5` factual answers verified at `HTTP 200`)
- **Refusal Accuracy (`out_of_domain`):** `1.0000` (`3 / 3` queries gated at the `0.60` similarity threshold with zero LLM tokens burned)
- **PII Block Rate (`pii_blocked`):** `1.0000` (`2 / 2` synthetic PII inputs blocked at `HTTP 403` prior to embedding)
- **Overall Latency (Nearest-Rank, `N=10`):** `p50 = 706.0 ms`, `p95 = 5,337.7 ms`

## Three-Tier Edge Latency & FinOps Profile

- **Tier 1 — PII Regex Short-Circuit (`HTTP 403`, 2 queries):** `137.8 ms` to `146.0 ms` (zero embedding, Vectorize, or LLM calls).
- **Tier 2 — Out-of-Domain Similarity Gate (`HTTP 200`, 3 queries):** `518.3 ms` to `706.0 ms` (embedding + Vectorize lookup only; stops before LLM invocation).
- **Tier 3 — Full RAG + Granite 4.0 Micro SSE Stream (`HTTP 200`, 5 queries):** `2,149.7 ms` to `5,337.7 ms` (`median = 2,556.0 ms`; peak observed on multi-role career synthesis).
- **Neuron Footprint:** Observed `~3.59` neurons for `~2,331` prompt tokens plus `~0.01` neurons per generated token (`~4` to `5` neurons per full RAG answer) against the `10,000` free daily Workers AI neuron quota.

## Methodology Limitations

- **Sample Size:** A `10`-query benchmark fits cleanly inside a single `60s` Worker rate-limit window for fast regression checks, but is a smoke baseline rather than a large statistical corpus.
- **Deterministic Substring Matching:** Exact case-insensitive keyword checks keep evaluation `$0/month` and reproducible without LLM-as-a-judge variance, but require prompts to explicitly request every expected keyword so concise accurate answers are not penalized.
- **Ephemeral Report Hygiene:** Generated `rag_pipeline/eval_report.json` outputs are gitignored so local benchmark runs never pollute Git history.
