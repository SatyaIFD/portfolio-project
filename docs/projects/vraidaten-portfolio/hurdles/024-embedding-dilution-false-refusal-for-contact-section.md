# Hurdle 024: Embedding Dilution Causing False-Negative Refusal on Contact Email Queries

- **Date:** 2026-12-10
- **Scope:** `docs/profile.md` section chunking and `bge-small-en-v1.5` retrieval recall at `SIMILARITY_THRESHOLD = 0.60`
- **Severity:** Medium (Live Edge AI assistant refused `"How can I contact Satyajit by email?"` despite `contact@vraidaten.com` being indexed)

## Symptoms

- After adding `contact@vraidaten.com` to `docs/profile.md` and syncing `119` vectors to `vraidaten-index`, querying `POST https://vraidaten.com/api/chat` with `"How can I contact Satyajit by email?"` returned `HTTP 200` (`text/plain`) with the similarity refusal message: `"I do not have access to that information in Satyajit's verified portfolio."`

## Root Cause

- `contact@vraidaten.com` was placed as a single bullet at the bottom of the dense `## Professional Summary` section alongside GCP, Terraform, TCS BPS, NEST, GDPR, HIPAA, and RPA content.
- Because `rag_pipeline/ingest.py` chunks Markdown by heading sections, embedding that multi-topic section with `@cf/baai/bge-small-en-v1.5` centered the vector around Cloud ML and enterprise operations, diluting cosine similarity for short contact/email queries below the production `0.60` gate.

## Resolution

- **Dedicated Semantic Section:** Extracted email, LinkedIn, GitHub, and contact disclaimer into a dedicated `## Direct Contact & Email` section in `docs/profile.md` so `ingest.py` emits a compact, single-intent vector focused strictly on contact queries.
- **Threshold Preserved:** Kept `SIMILARITY_THRESHOLD = 0.60` unchanged so out-of-domain refusal accuracy remained at `1.0000` without introducing false-positive retrieval noise.

## Prevention

- Avoid burying high-intent lookup facts (such as contact channels, credentials, or specific SLAs) inside long multi-topic overview sections; isolate distinct user intents under their own `##` headings so section-level embeddings stay sharp.
- Always run a live `/api/chat` smoke query after adding new factual categories to `docs/profile.md` rather than assuming vector upsert alone guarantees retrieval above threshold.
