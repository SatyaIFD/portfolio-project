# System Architecture & External Dependencies

## 1. Topology
1. **Local Ingestion (`rag_pipeline/` & `make sync-vectors`):** Dynamically discovers Markdown files, splits Markdown documents by section with inherited document and parent heading context (`split_markdown_sections`), enforces schema constraints (`rag_pipeline/schemas.py`), and injects credentials from Ubuntu's encrypted OS Keyring (`secret-tool`) to embed 384-dimensional chunks via `@cf/baai/bge-small-en-v1.5` with Git commit SHA lineage metadata.
2. **CI/CD Security Gate (`.github/` & `Makefile`):** Enforces Ruff (`PLR2004`), Mypy, TypeScript (`wrangler types && astro sync && tsc --noEmit`), Bandit, pip-audit, npm audit, detect-secrets, Pytest, and Trivy on push. Dependabot actively monitors Python (`uv`), NPM (`/site`), and GitHub Actions for zero-day CVEs.
3. **Edge Runtime (`site/`):** Astro 7 hybrid application deployed on Cloudflare Workers with Static Assets (`@astrojs/cloudflare`); `/api/chat` (`site/src/pages/api/chat.ts`) connects to Vectorize (`vraidaten-index`), native edge rate limiting (`RATE_LIMITER`), and Workers AI with Primary (`@cf/ibm-granite/granite-4.0-h-micro`) + Automatic Fallback (`@cf/google/gemma-4-26b-a4b-it`) model routing, while `/api/health` provides zero-Neuron serviceability checks.

## 2. External Dependencies & Integration Points
- **Cloudflare Workers with Static Assets & Observability:** Static asset hosting (`ASSETS`), serverless edge SSR execution, native rate limiting (`ratelimits`), and 100% sampled structured Logs & Traces (`observability`) configured via `site/wrangler.jsonc`.
- **Cloudflare Vectorize & Workers AI:** Managed 384-dimension cosine serverless vector database and index (`vraidaten-index`) and resilient Primary/Fallback LLM inference.
- **GitHub Actions & Dependabot:** Automated CI/CD, DevSecOps enforcement, and continuous vulnerability patching.

## Response Security Headers, Strict CSP & Metadata Assets
- Prerendered routes (`site/public/_headers`) and dynamic Worker endpoints (`site/src/middleware.ts`) emit HSTS (`max-age=31536000; includeSubDomains`), strict `Content-Security-Policy` (`script-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`, and `Permissions-Policy`.
- Pre-paint theme initialization (`/theme-init.js`) and toggle logic (`site/src/scripts/theme-toggle.ts`) are externalized alongside `vite.build.assetsInlineLimit: 0` in `site/astro.config.mjs` so zero inline `<script>` tags exist under `script-src 'self'`.
- Prerendered HTML routes send `Cache-Control: public, max-age=0, must-revalidate, no-transform` in `site/public/_headers` to prevent Cloudflare edge HTML script injection under strict `script-src 'self'` without overriding `/_astro/*` immutable caching.
- Static crawl and link-preview assets (`robots.txt`, `sitemap.xml`, and `1200x630` `og-image.png`) are served directly from `site/public/`.
