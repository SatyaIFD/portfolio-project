# Hurdle 029: Strict CSP (`script-src 'self'`), Astro Script Inlining & Cloudflare Edge Script Injection

- **Date:** 2026-12-30
- **Scope:** `site/astro.config.mjs`, `site/public/_headers`, `site/public/theme-init.js`, `site/src/scripts/theme-toggle.ts`, `site/src/layouts/Layout.astro`, `site/src/middleware.ts`
- **Severity:** Medium (Strict `Content-Security-Policy: script-src 'self'` exposed build-time Vite script inlining and post-Worker Cloudflare edge HTML injections)

## Symptoms

1. **Astro Build Rejection on Public Script:** Moving the pre-paint dark-mode snippet into `site/public/theme-init.js` without `is:inline` failed `astro build` because Vite refuses to bundle `public/` assets.
2. **Silent Vite Script Inlining:** Even after extracting `theme-toggle.ts` and `cert-lightbox.ts` into external TypeScript files, an automated HTML audit of `site/dist/client/**/*.html` caught Astro/Vite inlining both small modules (`706 B` and `685 B`) directly into `<script type="module">` tags, which `script-src 'self'` blocks.
3. **Live Browser CSP Violations Post-Deploy:** After verifying `0` inline scripts in the local build output, live browser DevTools on `https://vraidaten.com` reported CSP blocks for Cloudflare Web Analytics (`static.cloudflareinsights.com/beacon.min.js`) and a per-request inline `window.__CF$cv$params` script (`/cdn-cgi/challenge-platform/scripts/precursor/main.js`) whose SHA-256 hash rotated on every page load—even after disabling Bot Fight Mode on the Cloudflare Free plan.

## Root Cause

- In Astro, `<script is:inline src="/theme-init.js">` preserves a same-origin external `<script src>` tag without inlining code or running Vite bundling.
- Vite's default `4096`-byte `assetsInlineLimit` automatically inlines small bundled JS modules into prerendered HTML.
- Cloudflare's edge proxy injects Web Analytics and Bot Management JavaScript Detections (`__CF$cv$params`) *after* the Worker responds. On Free-plan zones, JavaScript Detections can remain active even when Bot Fight Mode is turned off in the dashboard, and its rotating per-request token prevents static CSP hashes.

## Resolution

- **Build-Time Externalization:** Added `is:inline` to `<script is:inline src="/theme-init.js">` and set `vite.build.assetsInlineLimit: 0` in `site/astro.config.mjs`, verified across all four prerendered HTML pages (`0` inline scripts).
- **Cloudflare Edge Suppression Without Weakening CSP:** Disabled Cloudflare Web Analytics JS auto-injection and Bot Fight Mode in the dashboard, and added `Cache-Control: public, max-age=0, must-revalidate, no-transform` to the HTML routes in `site/public/_headers` (Cloudflare skips JavaScript Detections injection when `no-transform` is present, while scoping to HTML routes preserves Astro's `/_astro/*` `immutable` cache rule).

## Prevention

- Audit built HTML under `site/dist/client/**/*.html` whenever tightening CSP to catch Vite inline thresholds before deployment.
- Keep `script-src 'self'` strict without `'unsafe-inline'`; suppress edge HTML mutators via `Cache-Control: no-transform` on HTML routes rather than relaxing CSP.
