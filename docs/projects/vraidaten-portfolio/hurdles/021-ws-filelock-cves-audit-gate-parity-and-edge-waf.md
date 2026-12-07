# Hurdle 021: Transitive `ws`/`filelock` CVEs, Local-CI Audit Gate Parity & Cloudflare Edge WAF

- **Date:** 2026-12-06
- **Scope:** Supply-chain security, secret-hygiene verification, and Edge API defense-in-depth
- **Severity:** High (Blocked CI via Trivy; zero live production credential exposure)

## Symptoms

- Trivy filesystem scanning (`CRITICAL,HIGH`) blocked the Phase 4 logbook mirror PR on `CVE-2026-140009` (`ws` `8.21.0` and `8.22.0` in `site/package-lock.json`), while local `make all` passed because `Makefile` used `--audit-level=critical`.
- Overnight advisories (`CVE-2026-144333` through `CVE-2026-144405`) flagged `filelock 4.2.9` in `uv.lock` across `pip-audit` and Dependabot.
- Six auto-generated JSDoc `@example` hex hashes inside `site/worker-configuration.d.ts` polluted `.secrets.baseline` with unverified false positives, which also triggered scanner-on-scanner warnings when auditing Git history with Gitleaks.

## Root Cause & Audit Findings

- **Audit Threshold Mismatch:** Running `npm audit --audit-level=critical` locally while Trivy enforced `CRITICAL,HIGH` in CI allowed `HIGH` transitive npm advisories (`ws` under `@cloudflare/vite-plugin` and `wrangler` → `miniflare`) to slip past local checks.
- **Historical Secret Audit (Gitleaks):** Full Git history scans across both `portfolio-project` (`71` commits) and `project-gcp-end2end` (`48` commits) confirmed zero leaked credentials; all 6 historical baseline entries traced strictly to generated Cloudflare `workerd` JSDoc examples in `site/worker-configuration.d.ts`.

## Resolution

- **Patched Dependencies (`0` Vulnerabilities):** Ran non-breaking `npm --prefix site audit fix` (`ws@8.23.1` deduped, `wrangler@4.171.0`, `miniflare@5.20261201.0-beta`, `@cloudflare/vite-plugin@1.72.1`) and `uv lock --upgrade-package filelock` (`filelock@4.3.3`) with zero overrides or `--force`.
- **Tightened Local/CI Parity:** Upgraded `Makefile` and `.github/workflows/ci-secops.yml` from `--audit-level=critical` to `--audit-level=high` so local `make all` matches Trivy.
- **Hardened `.gitignore` & Cleaned Baseline:** Added explicit credential/key exclusions (`secrets.json`, `*credentials*.json`, `*service-account*.json`, `*.pem`, `*.key`, `*.p12`, `*.pfx`) and excluded generated `site/worker-configuration.d.ts` consistently across `Makefile`, `.pre-commit-config.yaml`, and CI, reducing `.secrets.baseline` `results` to `{}`.
- **Cloudflare Edge WAF Hardening:** Verified sensitive dotfile probes (`/.env`, `/.git/HEAD`, `/.secrets.baseline`, `/secrets.json`, `/wrangler.jsonc`) and unauthorized `POST /api/chat` origins return `HTTP 403` directly at Cloudflare's edge before invoking the Worker, while `/`, `/projects/`, and `/logbook/` return `HTTP 200`.

## Prevention

- Keep local `Makefile` security thresholds identical to CI (`--audit-level=high`, `pip-audit`, `bandit`, `detect-secrets`).
- Exclude only machine-generated lockfiles and runtime type definitions from `detect-secrets` so `.secrets.baseline` remains `{}` and any real finding stands out immediately.
