# Security Policy

## Core Security Invariants
- **Zero Plaintext Secrets:** No Cloudflare API tokens, account IDs, or `.env` files are ever committed. Local deployment and vector operations fetch credentials on demand from the Linux OS keyring (`secret-tool` / `libsecret`), and CI builds run offline without credentials.
- **Strict Content Security Policy & Edge Hardening:** Static routes (`site/public/_headers`) and dynamic Worker endpoints (`site/src/middleware.ts`) enforce HSTS (`includeSubDomains`), strict `Content-Security-Policy` (`script-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `X-Frame-Options: DENY`, and `Permissions-Policy`. Prerendered HTML routes emit `Cache-Control: no-transform` to prevent edge script injection, and CI enforces zero inline `<script>` tags across all built HTML pages.
- **Zero-PII Edge-RAG Guardrails:** `/api/chat` enforces Edge WAF rules, Cloudflare rate limiting (`10 req/60s`), strict JSON/length validation, GDPR PII pattern blocking before inference, and `workers_dev: false` to eliminate bypass domains.
- **Automated Supply-Chain & Static Analysis:** Every pull request is gated by 40-char SHA-pinned GitHub Actions running `ruff`, `mypy`, `tsc`, `bandit`, `pip-audit`, `npm audit --audit-level=high`, `detect-secrets`, `pytest`, Trivy filesystem scanning, and the offline Astro + CSP build check.

## Reporting a Vulnerability
If you discover a security concern in this repository or on `vraidaten.com`, please open a private security advisory via GitHub Security Advisories rather than posting sensitive exploit details in a public issue.
