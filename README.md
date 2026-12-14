# VraiDaten — Edge-RAG Engineering Portfolio & Live Logbook

Live production site: **[https://vraidaten.com](https://vraidaten.com)** · Engineering Logbook: **[https://vraidaten.com/logbook/](https://vraidaten.com/logbook/)**

A $0/month, security-hardened engineering portfolio built with **Astro 7**, **Tailwind CSS v4**, **Cloudflare Workers**, **Cloudflare Vectorize**, and **Workers AI**. It hosts a live, single-source-of-truth architectural logbook (mirroring standalone project repositories automatically) alongside an EU AI Act-transparent Edge-RAG assistant grounded strictly in repository documentation.

## Architecture & Data Flow

```mermaid
flowchart LR
    subgraph Local["Local Ingestion, Pruning & DevSecOps Pipeline (Python 3.13 + uv)"]
        A["docs/ Markdown<br/>(Portfolio + Mirrored GCP Docs)"] --> B["rag_pipeline.ingest<br/>Section Chunking + Git SHA Lineage"]
        B --> C["rag_pipeline.embed<br/>Batched bge-small-en-v1.5 (384-d)"]
        C --> P["rag_pipeline.prune<br/>Stale Vector Cleanup + 5xx Backoff"]
    end

    subgraph Edge["Cloudflare Edge Runtime (Workers + Astro 7 · workers_dev: false)"]
        C -->|"wrangler vectorize upsert"| D[("Vectorize Index<br/>vraidaten-index")]
        P -->|"delete_by_ids"| D
        U["Browser / Client"] -->|"Static Pages"| S["Astro 7 Prerendered Assets<br/>/, /projects, /logbook, /contact"]
        U -->|"POST /api/chat"| G["Edge Guardrails<br/>WAF + Origin Check · 10 req/60s · Strict JSON · PII Filter"]
        G -->|"Query Embed + Top-6 (cos >= 0.60)"| D
        D --> M1["Primary SLM<br/>@cf/ibm-granite/granite-4.0-h-micro"]
        M1 -->|"Automatic Failover"| M2["Fallback LLM<br/>@cf/google/gemma-4-26b-a4b-it"]
        M1 --> U
        M2 --> U
    end
## Verification & Quality Gates

* **DevSecOps CI (`.github/workflows/ci-secops.yml`):** All third-party GitHub Actions pinned to 40-character commit SHAs; enforces `ruff`, `mypy`, `tsc`, `bandit`, `pip-audit`, `npm audit --audit-level=high`, `detect-secrets`, `pytest` (`68` tests, `93.1%` coverage), Trivy (`HIGH,CRITICAL`), and an offline credential-free `astro build` gate.
* **RAG Evaluation (`make evaluate`):** Live 10-case deterministic smoke benchmark (`5` in-domain, `3` out-of-domain refusal, `2` GDPR PII block) verified against `vraidaten-index` and `POST https://vraidaten.com/api/chat`.
* **Operations & Runbook:** See [`docs/projects/vraidaten-portfolio/runbook.md`](https://www.google.com/search?q=docs/projects/vraidaten-portfolio/runbook.md) and [`docs/projects/vraidaten-portfolio/known-limitations.md`](https://www.google.com/search?q=docs/projects/vraidaten-portfolio/known-limitations.md).
