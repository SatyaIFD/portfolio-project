# Hurdle 023: `www` Subdomain WAF `403` & Frontend Non-JSON Response Masking

- **Date:** 2026-12-08
- **Scope:** Cloudflare Edge domain routing (`www.vraidaten.com` vs. `vraidaten.com`) and browser chat client (`site/src/scripts/chat-client.ts`)
- **Severity:** High (Broke live chat widget for visitors entering via `www.vraidaten.com` and masked plain-text Worker errors/refusals)

## Symptoms

- Submitting a valid prompt in the browser chat widget displayed `"Network error communicating with /api/chat."` even though `POST https://vraidaten.com/api/chat` returned `HTTP 200` and streamed tokens cleanly via `curl`.
- Probing `POST https://www.vraidaten.com/api/chat` with `Origin: https://www.vraidaten.com` returned a Cloudflare Edge `HTTP 403` HTML block page.

## Root Cause

- **Origin Mismatch at the Edge:** Both `vraidaten.com` and `www.vraidaten.com` were bound to the Worker, while `ALLOWED_ORIGIN` and the Cloudflare Edge WAF rule strictly permitted only `https://vraidaten.com`. Visiting via `www` caused browsers to send `Origin: https://www.vraidaten.com`, triggering an Edge `403` HTML response.
- **Unconditional JSON Parsing in `chat-client.ts`:** On any `!response.ok`, the client called `await response.json()` without checking `Content-Type`. Cloudflare's `text/html` `403` page and the Worker's own `text/plain` `400`/`403`/`429` error responses threw `SyntaxError` inside `try/catch`, displaying the misleading `"Network error communicating with /api/chat."` fallback.
- **Plain-Text `200` Similarity Refusal Gap:** Out-of-domain refusals from `chat.ts` return `HTTP 200` with `text/plain`, which previously bypassed the JSON branch and entered the SSE `data:` parser, producing `"Stream completed with no output tokens."`

## Resolution

- **Canonical `www` → Apex `301` Redirect (Cloudflare):** Added a Cloudflare Dynamic Redirect Rule redirecting `www.vraidaten.com/*` (`301`, preserving path and query string) to `https://vraidaten.com/*` so all browser sessions use the single WAF-approved apex origin.
- **Content-Type-Safe Client Handling (`chat-client.ts`):** Read `!response.ok` bodies via `response.text()`, parsing JSON only when `application/json`, suppressing raw `text/html` error pages with a clear HTTP status message, and rendering plain-text Worker errors (`400`/`403`/`429`) directly. Added a non-SSE `200` branch so plain-text similarity refusals render cleanly in the chat bubble.

## Prevention

- Canonicalize `www` to apex via `301` redirect whenever Edge WAF rules and CORS policies pin a single apex origin.
- Never call `response.json()` inside a generic `catch` block without checking `Content-Type` first, and verify both `text/plain` refusals and `403`/`429` error paths in the browser after deploying Worker or WAF changes.
