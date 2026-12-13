# Hurdle 026: Packed Git Refs, Embedding Batching, Stale Vector Pruning & Offline CI Builds

- **Date:** 2026-12-13
- **Scope:** `rag_pipeline/ingest.py`, `rag_pipeline/embed.py`, `rag_pipeline/prune.py`, `Makefile`, `site/astro.config.mjs`, and `.github/workflows/ci-secops.yml`
- **Severity:** Medium (Four latent operational failure modes across Git GC, corpus growth, document deletion, and CI build verification)

## Symptoms

- `get_current_git_commit()` in `rag_pipeline/ingest.py` failed with `Git ref file not found` whenever `git gc` moved loose refs from `.git/refs/heads/` into `.git/packed-refs`.
- `rag_pipeline/embed.py` sent the entire corpus (`130+` chunks) in a single Workers AI HTTP POST, risking batch-size caps or request timeouts as documentation grows.
- Deleting or renaming Markdown documents left orphaned vectors permanently inside Cloudflare Vectorize (`vraidaten-index`) because `wrangler vectorize upsert` only overwrites matching IDs.
- Running `npm --prefix site run build` without Cloudflare credentials failed during static prerendering because `@astrojs/cloudflare` defaulted to `prerenderEnvironment: 'workerd'`, attempting to establish a live remote binding proxy session for `AI` and `VECTOR_INDEX`—preventing GitHub Actions CI from running an Astro build gate.

## Root Cause

- Native `.git/HEAD` parsing checked only loose ref files and omitted `.git/packed-refs` fallback.
- `fetch_embeddings()` lacked chunked batch iteration over input texts.
- `make sync-vectors` ran `ingest -> embed -> upsert` with no post-upsert reconciliation against live index IDs.
- `site/astro.config.mjs` left `prerenderEnvironment` at its default `'workerd'` even though all four static pages prerender purely from local files and `import.meta.glob`.

## Resolution

- **Pure-Python Packed-Refs Fallback (`rag_pipeline/ingest.py`):** Added `_resolve_packed_ref()` to parse `.git/packed-refs` (skipping `#` comments and `^` peeled lines) when a loose ref file is absent, keeping zero `subprocess` calls for Bandit hygiene.
- **Defensive Embedding Batching (`rag_pipeline/embed.py`):** Split single-batch requests into `_fetch_embedding_batch()` and batched `fetch_embeddings()` at `DEFAULT_BATCH_SIZE = 50` with empty-input short-circuiting and positive-size validation.
- **Automated Stale Vector Pruning (`rag_pipeline/prune.py` + `Makefile`):** Added a stdlib-only Vectorize v2 pruning module using paginated `/list` and batched `/delete_by_ids` (with an empty-payload safety guard and exponential-backoff retries on transient `429`/`502`/`503`/`504` post-upsert snapshot delays) wired into `make sync-vectors` immediately after upsert.
- **Offline CI Build Gate (`site/astro.config.mjs` + `ci-secops.yml`):** Set `prerenderEnvironment: 'node'` in `@astrojs/cloudflare` so static routes prerender offline while on-demand Worker routes (`/api/chat`, `/api/health`) remain on `workerd`, and added `npm --prefix site run build` to GitHub Actions CI.
- **Test Coverage:** Expanded the Python test suite from `47` to `68` passing tests (`93.14%` total coverage: `ingest.py` `88%`, `embed.py` `99%`, `prune.py` `97%`).

## Prevention

- Keep every build and ingestion stage runnable offline or under strict batch/safety bounds, and enforce `npm --prefix site run build` in CI on every pull request so frontend and prerender regressions fail before merge.
