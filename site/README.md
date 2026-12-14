# VraiDaten Edge Frontend & Worker (`site/`)

Astro 7 + Tailwind CSS v4 + Cloudflare Workers package powering **[https://vraidaten.com](https://vraidaten.com)** and its grounded Edge RAG API (`/api/chat`, `/api/health`).

For full system architecture, DevSecOps gates, and RAG ingestion/evaluation documentation, see the root [`README.md`](../README.md) and [`docs/projects/vraidaten-portfolio/`](../docs/projects/vraidaten-portfolio/).

## Local Commands (Run from Repository Root)

| Command | Action |
| :--- | :--- |
| `npm --prefix site ci` | Clean install from `site/package-lock.json` |
| `npm --prefix site run typecheck` | Generate Wrangler binding types (`wrangler types`), run `astro sync`, and check TypeScript (`tsc --noEmit`) |
| `npm --prefix site run build` | Offline static prerender (`prerenderEnvironment: 'node'`) + Cloudflare Worker bundle output to `site/dist/` |
| `npm --prefix site audit --audit-level=high` | Check production/dev dependencies for High/Critical advisories |
| `make deploy` | Build and deploy Worker + static assets to `vraidaten.com` using Linux `libsecret` OS Keyring credentials |
