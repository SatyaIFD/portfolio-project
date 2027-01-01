# VraiDaten — Edge-RAG Engineering Portfolio & Live Logbook

**Live Site:** [vraidaten.com](https://vraidaten.com) · **Engineering Logbook:** [vraidaten.com/logbook](https://vraidaten.com/logbook/)

A **$0/month**, security-hardened engineering portfolio built with **Astro 7**, **Tailwind CSS v4**, **Cloudflare Workers**, **Cloudflare Vectorize**, and **Workers AI**. It hosts a single-source-of-truth architectural logbook (mirroring standalone project repos) alongside an EU AI Act-transparent Edge-RAG assistant grounded strictly in repository docs.

## Architecture Overview

```mermaid
flowchart LR
    DOCS["docs/ Markdown"] --> PIPE["Ingest, Embed & Prune (Python 3.13)"]
    PIPE --> VEC[("Cloudflare Vectorize (vraidaten-index)")]
    USER["Browser"] -->|"Static Pages"| SITE["Astro 7 Prerendered Assets"]
    USER -->|"POST /api/chat"| GUARD["WAF + Rate Limit + JSON/PII Guard"]
    GUARD --> VEC
    VEC --> SLM["Primary SLM (granite-4.0-h-micro)"]
    SLM -->|"Failover"| LLM["Fallback LLM (gemma-4-26b-a4b-it)"]
    SLM --> USER
    LLM --> USER
```

## System at a Glance

| Layer | Implementation | Key Guardrail |
| :--- | :--- | :--- |
| **Frontend & Logbook** | Astro 7 (`7.5.2`) + Tailwind CSS v4 prerendered on Cloudflare Workers | `workers_dev: false`; `www` to apex `301` redirect; zero runtime secrets |
| **Security Headers & SEO** | `site/public/_headers`, `site/src/middleware.ts`, `robots.txt`, `sitemap.xml`, `og-image.png` | Strict CSP (`script-src 'self'`), HSTS, `nosniff`, `DENY`, Referrer & Permissions Policy |
| **Edge-RAG API** | `POST /api/chat` + `GET /api/health` on Workers AI & Vectorize (`169` chunks) | Edge WAF, `10 req/60s` rate limit, browser Origin guard, strict JSON & PII filter |
| **Ingestion & Pruning** | Python 3.13 (`uv`) section chunking, batched `bge-small-en-v1.5`, stale pruning | Git SHA lineage (`packed-refs` safe), empty-payload guard, `5xx` retry backoff |
| **DevSecOps CI** | `.github/workflows/ci-secops.yml` (40-char SHA-pinned Actions) | `ruff`, `mypy`, `tsc`, `bandit`, `pip-audit`, `npm audit`, Trivy, offline `astro build` + zero-inline-script CSP gate |
| **Testing & Eval** | `pytest` (`68` tests, `93.1%` coverage) + live 10-case RAG smoke suite | `recall@6`, keyword grounding, out-of-domain refusal, and GDPR PII block checks |

## Local Quickstart

Run all local quality, type, security, and unit test gates:

```bash
make all
```

Re-ingest docs, upsert embeddings, prune stale vectors, deploy, and evaluate live:

```bash
make sync-vectors
make deploy
make evaluate
```

## Engineering Documentation (`docs/`)

- [Profile & Background](docs/profile.md) — Career summary, certifications, and project index.
- **VraiDaten Portfolio (`docs/projects/vraidaten-portfolio/`):**
  - [Architecture](docs/projects/vraidaten-portfolio/architecture.md) · [Requirements](docs/projects/vraidaten-portfolio/requirements.md) · [RAG Evaluation](docs/projects/vraidaten-portfolio/rag-evaluation.md)
  - [Runbook](docs/projects/vraidaten-portfolio/runbook.md) · [Known Limitations](docs/projects/vraidaten-portfolio/known-limitations.md)
  - [ADRs (`001`–`013`)](docs/projects/vraidaten-portfolio/decisions/) · [Operational Hurdles (`001`–`029`)](docs/projects/vraidaten-portfolio/hurdles/)
- **Mirrored GCP MLOps Project (`docs/projects/gcp-end-to-end/`):**
  - Canonical specs (`6`), ADRs (`7`), and operational hurdles (`9`) mirrored one-way from [`SatyaIFD/project-gcp-end2end`](https://github.com/SatyaIFD/project-gcp-end2end).
