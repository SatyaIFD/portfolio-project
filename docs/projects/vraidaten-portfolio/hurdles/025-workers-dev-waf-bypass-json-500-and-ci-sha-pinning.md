# Hurdle 025: `workers.dev` WAF Bypass, Malformed JSON `500`s & Mutable CI Action Refs

- **Date:** 2026-12-12
- **Scope:** `site/wrangler.jsonc`, `site/src/pages/api/chat.ts`, and `.github/workflows/ci-secops.yml`
- **Severity:** High (Public `*.workers.dev` route bypassed zone WAF rules; malformed/null JSON returned `HTTP 500`; Trivy ran from mutable `@master`)

## Symptoms

- Probing `POST https://vraidaten-portfolio.satya-portfolio.workers.dev/api/chat` with no `Origin` header returned `HTTP 200` directly from the Worker, bypassing all Cloudflare zone WAF rules configured on `vraidaten.com`.
- Sending malformed JSON or a bare `null` payload to `/api/chat` threw an unhandled exception inside `POST`, returning `HTTP 500` instead of `HTTP 400`.
- `.github/workflows/ci-secops.yml` referenced `aquasecurity/trivy-action@master` alongside mutable major tags (`@v4`, `@v3`, `@v7`), exposing the CI security gate to upstream ref drift.

## Root Cause

- `site/wrangler.jsonc` retained `"workers_dev": true` after custom domain binding, keeping a second public endpoint outside the `vraidaten.com` zone WAF.
- `site/src/pages/api/chat.ts` emitted `Access-Control-Allow-Origin` response headers without checking `request.headers.get("Origin")` in code, and called `await request.json()` outside a dedicated parse guard before dereferencing `body.prompt`.
- Workflow steps used branch and floating major-version tags instead of immutable 40-character Git commit SHAs.

## Resolution

- **Killed `workers.dev` Bypass:** Set `"workers_dev": false` in `site/wrangler.jsonc` so the Worker only serves traffic routed through `vraidaten.com` and its Cloudflare Edge WAF.
- **Worker-Level Defense-in-Depth (`chat.ts`):** Added an explicit `request.headers.get("Origin") !== allowedOrigin` check returning `HTTP 403` (`origin_rejected`) plus `Vary: Origin`. Because HTTP `Origin` headers can be spoofed by non-browser clients, this serves as browser cross-origin defense-in-depth alongside WAF and rate limiting rather than cryptographic authentication.
- **Strict `400` Request Validation (`chat.ts`):** Wrapped `await request.json()` in a dedicated `try/catch` (`invalid_json_body`) and verified `parsedBody` is a non-null, non-array object with a string `prompt` before trimming.
- **Immutable CI Supply Chain:** Pinned `actions/checkout`, `astral-sh/setup-uv`, `actions/setup-node`, and `aquasecurity/trivy-action` to verified 40-character release commit SHAs in `.github/workflows/ci-secops.yml`.

## Prevention

- Always disable `"workers_dev"` once custom domains and zone WAF rules are active.
- Test negative boundary payloads (malformed JSON, `null`, arrays, missing `Origin`) against live endpoints after every API hardening change.
- Pin all third-party GitHub Actions to full commit SHAs with version comments and keep them updated via Dependabot.
